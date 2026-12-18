"""
Batch API management: request formatting, submission, status tracking, and result parsing.
"""

import asyncio
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional, Type

import logging

import anthropic
from pydantic import BaseModel, ValidationError

from lib.llm import (
    DEFAULT_MODEL,
    NO_FORCED_TOOL_MODELS,
    _pydantic_to_tool_schema,
    call_llm_parse_async,
    get_anthropic_client,
    structured_tool_params,
    tool_call_instruction,
)
from lib.stats import format_time

logger = logging.getLogger(__name__)

# TYPE_CHECKING avoids circular import; CacheManager is only needed for type hints
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from lib.cache import CacheManager


def _require_all_properties(schema: dict) -> dict:
    """Mark every property of every object in a JSON schema as required.

    Strict tool use lets the model leave out optional properties, and it does:
    a list field with a default (e.g. findings) comes back missing. Optional
    fields stay nullable through their anyOf/null type, so requiring them is safe.
    """
    if isinstance(schema, dict):
        if schema.get("type") == "object" and "properties" in schema:
            schema["required"] = list(schema["properties"])
        for value in schema.values():
            _require_all_properties(value)
    elif isinstance(schema, list):
        for item in schema:
            _require_all_properties(item)
    return schema


def format_batch_request(
    custom_id: str,
    prompt: str,
    response_format: Type[BaseModel] = None,
    model: str = None,
    system: str = None,
    max_tokens: int = 64000,
    user_cached_prefix: str = None,
    tools: list[dict] = None,
) -> dict:
    """
    Format a single request for Anthropic Message Batches API submission.

    Used by batch_definitions.py for async batch processing.

    Args:
        custom_id: Unique identifier for matching results (e.g., "doc_12345")
        prompt: User prompt/message (document-specific content)
        response_format: Pydantic model for structured output (mutually exclusive with tools)
        model: Model name (default: DEFAULT_MODEL)
        system: Optional system message (static, cached across requests)
        user_cached_prefix: Optional prefix for user message that's shared across
            requests (e.g., issue config, batch context). Gets cache_control applied.
        tools: Optional list of tool definitions (e.g., web_search). When provided,
            response_format is ignored and model decides when to use tools.

    Returns:
        Dict formatted for client.beta.messages.batches.create()

    Example with structured output (Pydantic model):
        request = format_batch_request(
            custom_id=f"doc_{doc_id}",
            prompt=parts['user'],
            response_format=DefinitionsResponse,
            system=parts['system'],
        )

    Example with server tools (e.g., web search):
        request = format_batch_request(
            custom_id=f"tier3_{unit_id}",
            prompt=tier3_prompt,
            system=system_prompt,
            tools=[web_search_tool],  # Model decides when to search
        )
    """
    if model is None:
        model = DEFAULT_MODEL

    # Models without forced tool use need to be asked for the tool call
    if response_format and not tools and model in NO_FORCED_TOOL_MODELS:
        prompt = f"{prompt}\n\n{tool_call_instruction(response_format.__name__)}"

    # Build user message content
    if user_cached_prefix:
        # Use multi-part content with cache_control on the shared prefix
        user_content = [
            {
                "type": "text",
                "text": user_cached_prefix,
                "cache_control": {"type": "ephemeral"}
            },
            {
                "type": "text",
                "text": prompt,
            }
        ]
    else:
        user_content = prompt

    params = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": user_content}],
    }

    # Add tools - either server tools (like web_search) or structured output tool
    if tools:
        # Server tools (e.g., web_search) - model decides when to use them
        params["tools"] = tools
        # Don't set tool_choice - let model decide when to search
    elif response_format:
        # Structured output via Pydantic model
        tool = _pydantic_to_tool_schema(response_format)
        if model in NO_FORCED_TOOL_MODELS:
            # Without forced tool use, a strict tool keeps the input on schema
            # (nested lists otherwise come back malformed). transform_schema moves
            # bounds such as ge/le, which strict mode rejects, into descriptions;
            # the Pydantic model still enforces them when results are parsed.
            from anthropic import transform_schema
            schema = _require_all_properties(transform_schema(response_format))
            tool = {**tool, "input_schema": schema, "strict": True}
        params["tools"] = [tool]
        params.update(structured_tool_params(model, tool["name"]))
    # If neither tools nor response_format, no tools in request

    # Add system message with cache_control for prompt caching
    # See: https://docs.anthropic.com/en/docs/build-with-claude/prompt-caching
    if system:
        params["system"] = [
            {
                "type": "text",
                "text": system,
                "cache_control": {"type": "ephemeral"}
            }
        ]

    return {
        "custom_id": custom_id,
        "params": params,
    }


class BatchManager:
    """
    Manages Anthropic Message Batches API operations.

    Provides a reusable interface for:
    - Submitting batches
    - Checking batch status
    - Processing batch results
    - Managing batch directories for caching

    Usage:
        manager = BatchManager(batches_dir=Path("data/outputs/batches"))

        # Submit a batch
        batch_id = manager.submit_batch(
            requests=formatted_requests,
            batch_name="compliance_NJ_3A",
            metadata={"state": "NJ", "title": "3A"}
        )

        # Check status
        status = manager.get_batch_status(batch_id)

        # Process results when complete
        for result in manager.get_batch_results(batch_id):
            # result has custom_id, result.type, result.message, etc.
            pass
    """

    def __init__(self, batches_dir: Path = None, client=None):
        """
        Initialize batch manager.

        Args:
            batches_dir: Directory to store batch metadata (default: None, no caching)
            client: Anthropic client (default: creates one using env var)
        """
        self.batches_dir = batches_dir
        self.client = client or get_anthropic_client()

        if batches_dir:
            batches_dir.mkdir(parents=True, exist_ok=True)

    def _create_unique_batch_dir(self, dir_name: str) -> Path:
        """Create a new folder for a batch and return it.

        Folder names end in a timestamp with one-second resolution. Two
        batches submitted in the same second used to share a folder, and the
        second one overwrote the first one's batch_info.json and requests.json.
        A name that is taken gets a numeric suffix instead.
        """
        self.batches_dir.mkdir(parents=True, exist_ok=True)
        candidate = self.batches_dir / dir_name
        suffix = 2
        while True:
            try:
                candidate.mkdir()
                return candidate
            except FileExistsError:
                candidate = self.batches_dir / f"{dir_name}_{suffix}"
                suffix += 1

    def submit_batch(
        self,
        requests: list,
        batch_name: str = None,
        metadata: dict = None,
    ) -> str:
        """
        Submit a batch of requests to Anthropic.

        Args:
            requests: List of formatted batch requests (from format_batch_request)
            batch_name: Optional name for the batch directory
            metadata: Optional metadata to store with batch info

        Returns:
            Batch API ID (e.g., "msgbatch_xxx")

        Raises:
            Exception if batch submission fails
        """
        import time as _time
        max_retries = 5
        for attempt in range(max_retries):
            try:
                batch = self.client.beta.messages.batches.create(requests=requests)
                break
            except Exception as e:
                if attempt < max_retries - 1:
                    wait = 2 ** attempt * 5  # 5s, 10s, 20s, 40s
                    print(f"      Batch submission failed (attempt {attempt + 1}/{max_retries}): {e}")
                    print(f"      Retrying in {wait}s...")
                    _time.sleep(wait)
                else:
                    raise
        batch_id = batch.id

        # Save batch info locally if batches_dir is set
        if self.batches_dir:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            dir_name = f"{batch_name}_{timestamp}" if batch_name else f"batch_{timestamp}"
            batch_dir = self._create_unique_batch_dir(dir_name)

            batch_info = {
                'batch_api_id': batch_id,
                'created_at': datetime.now().isoformat(),
                'total_requests': len(requests),
                'status': 'submitted',
                **(metadata or {}),
            }

            with open(batch_dir / 'batch_info.json', 'w') as f:
                json.dump(batch_info, f, indent=2)

            # Save requests for later retrieval (for Langfuse logging)
            requests_file = batch_dir / 'requests.json'
            with open(requests_file, 'w') as f:
                json.dump({r['custom_id']: r for r in requests}, f, indent=2)

            # Add batch_id -> directory mapping for fast lookup
            mapping_file = self.batches_dir / 'batch_mapping.json'
            mapping = {}
            if mapping_file.exists():
                mapping = json.loads(mapping_file.read_text())
            mapping[batch_id] = str(batch_dir)
            mapping_file.write_text(json.dumps(mapping, indent=2))

        return batch_id

    def _batch_covers_requests(self, batch_dir: str, requests: list[dict]) -> bool:
        """
        True if the batch saved in batch_dir was built from exactly these requests.

        A batch is only worth resuming if it answers the questions being asked
        now. Without this check, an old finished batch with the same name prefix
        is "resumed" forever, and its results are attached to documents whose
        text, summary or prompt has changed since.
        """
        requests_file = Path(batch_dir) / 'requests.json'
        try:
            stored = json.loads(requests_file.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError):
            return False
        for request in requests:
            saved = stored.get(request.get('custom_id'))
            if saved is None or saved.get('params') != request.get('params'):
                return False
        return True

    def find_resumable_batch(self, batch_name: str, expected_count: int = 0,
                             requests: Optional[list[dict]] = None) -> Optional[str]:
        """
        Check if there's a resumable batch matching the given batch_name prefix.

        Cross-references active Anthropic batches with local batch_mapping.json
        to find a batch that was submitted but never polled to completion.
        Also checks for batches that completed but were never imported (e.g.,
        if the polling process died after the batch finished but before DB import).

        Args:
            batch_name: The batch name prefix to match (e.g., "NY_multi_tier1")
            expected_count: If > 0, only match batches with at least this many
                requests (prevents matching a small test batch when resuming a
                large production run)
            requests: The requests about to be submitted. When given, a batch is
                only resumed if its saved requests.json holds every one of them
                with identical params, so results are never reused for changed
                documents or prompts.

        Returns:
            Batch API ID if a resumable batch is found, None otherwise
        """
        if not self.batches_dir:
            return None

        # Load local mapping: batch_id -> directory path
        mapping_file = self.batches_dir / 'batch_mapping.json'
        if not mapping_file.exists():
            return None

        try:
            mapping = json.loads(mapping_file.read_text())
        except (json.JSONDecodeError, IOError):
            return None

        # Find batch IDs whose directory name starts with our batch_name
        candidate_ids = []
        for batch_id, dir_path in mapping.items():
            dir_name = Path(dir_path).name
            if dir_name.startswith(batch_name):
                candidate_ids.append(batch_id)

        if requests is not None:
            candidate_ids = [batch_id for batch_id in candidate_ids
                             if self._batch_covers_requests(mapping[batch_id], requests)]

        if not candidate_ids:
            return None

        # Check which candidates are still active at Anthropic
        active = self.list_active_batches()
        active_ids = {b['batch_id'] for b in active}

        for batch_id in reversed(candidate_ids):  # most recent first
            if batch_id in active_ids:
                # Verify request count if expected_count is set
                if expected_count > 0:
                    active_info = next((b for b in active if b['batch_id'] == batch_id), None)
                    if active_info:
                        total = active_info.get('processing', 0) + active_info.get('succeeded', 0)
                        if total < expected_count:
                            continue
                print(f"  Found resumable in-flight batch: {batch_id}")
                return batch_id

        # Also check if any candidate completed but wasn't imported
        for batch_id in reversed(candidate_ids):
            if batch_id not in active_ids:
                try:
                    status = self.get_batch_status(batch_id)
                    if status['status'] == 'ended' and status['succeeded'] > 0:
                        # Verify request count matches
                        if expected_count > 0 and status['succeeded'] < expected_count:
                            continue
                        print(f"  Found completed-but-unimported batch: {batch_id} ({status['succeeded']} succeeded)")
                        return batch_id
                except anthropic.APIStatusError as e:
                    if e.status_code in (401, 403):
                        raise  # Auth errors should not be silently caught
                    logger.debug("Could not check batch %s status: %s", batch_id, e)
                    continue
                except Exception as e:
                    logger.debug("Could not check batch %s status: %s", batch_id, e)
                    continue

        return None

    def list_active_batches(self) -> list[dict]:
        """
        List all in-progress batches from the API.

        Returns:
            List of dicts with batch_id and request_counts for active batches
        """
        active = []
        try:
            batches = self.client.beta.messages.batches.list(limit=100)
            for batch in batches.data:
                if batch.processing_status == 'in_progress':
                    active.append({
                        'batch_id': batch.id,
                        'created_at': batch.created_at,
                        'processing': batch.request_counts.processing if batch.request_counts else 0,
                        'succeeded': batch.request_counts.succeeded if batch.request_counts else 0,
                    })
        except anthropic.APIStatusError as e:
            if e.status_code in (401, 403):
                raise  # Auth errors should not be silently caught
            print(f"Warning: Could not list batches from API: {e}")
        return active

    def get_batch_status(self, batch_id: str) -> dict:
        """
        Get status of a batch.

        Args:
            batch_id: Batch API ID

        Returns:
            Dict with:
                - status: 'in_progress', 'ended', 'canceling', 'canceled'
                - succeeded: count of succeeded requests
                - errored: count of errored requests
                - expired: count of expired requests
                - processing: count of still-processing requests
                - total: total request count
        """
        batch = self.client.beta.messages.batches.retrieve(batch_id)
        counts = batch.request_counts

        return {
            'status': batch.processing_status,
            'succeeded': counts.succeeded if counts else 0,
            'errored': counts.errored if counts else 0,
            'expired': counts.expired if counts else 0,
            'canceled': counts.canceled if counts else 0,
            'processing': counts.processing if counts else 0,
            'total': (counts.succeeded + counts.errored + counts.expired +
                     counts.canceled + counts.processing) if counts else 0,
        }

    def poll_until_complete(
        self,
        batch_id: str,
        poll_interval: int = 30,
        timeout: int = 3600 * 48,
        log: Callable[[str], None] = print,
    ) -> dict:
        """
        Poll a batch until complete with progress reporting and timeout.

        Args:
            batch_id: Batch API ID
            poll_interval: Seconds between polls
            timeout: Max seconds to wait (default: 48 hours)
            log: Logging function (default: print)

        Returns:
            Final status dict from get_batch_status

        Raises:
            TimeoutError: If batch doesn't complete within timeout
            Exception: If polling fails after max retries
        """
        start_time = time.time()
        last_progress = 0
        retry_count = 0
        max_retries = 5
        poll_count = 0

        log(f"  Polling batch {batch_id[:20]}... (every {poll_interval}s)")

        while True:
            elapsed = time.time() - start_time
            if elapsed > timeout:
                error_msg = f"Batch timed out after {format_time(elapsed)}"
                log(f"  {error_msg}")
                raise TimeoutError(error_msg)

            try:
                status = self.get_batch_status(batch_id)
                retry_count = 0
                poll_count += 1

                if status["status"] == "ended":
                    log(f"  Batch complete in {format_time(elapsed)}")
                    log(f"    Succeeded: {status['succeeded']}, Errored: {status['errored']}")
                    return status

                completed = status.get("succeeded", 0) + status.get("errored", 0)
                total = status.get("total", 0)
                processing = status.get("processing", 0)

                if completed > last_progress and total > 0:
                    rate = completed / elapsed if elapsed > 0 else 0
                    remaining = (total - completed) / rate if rate > 0 else 0
                    eta = format_time(remaining)
                    log(f"  Progress: {completed}/{total} ({processing} processing) ETA: {eta}")
                    last_progress = completed
                else:
                    # Always show something so the user knows it's alive
                    log(f"  Waiting... {completed}/{total} done, {processing} processing ({format_time(elapsed)} elapsed)")

            except Exception as e:
                retry_count += 1
                if retry_count > max_retries:
                    error_msg = f"Batch polling failed after {max_retries} retries: {e}"
                    log(f"  {error_msg}")
                    raise

                backoff = min(60, 2 ** retry_count)
                log(f"  API error (attempt {retry_count}/{max_retries}): {e}")
                log(f"      Retrying in {backoff}s...")
                time.sleep(backoff)
                continue

            time.sleep(poll_interval)

    def get_batch_results(self, batch_id: str):
        """
        Get results from a completed batch.

        Args:
            batch_id: Batch API ID

        Yields:
            Result objects with:
                - custom_id: The ID you provided when submitting
                - result.type: 'succeeded', 'errored', 'expired', 'canceled'
                - result.message: The response message (if succeeded)
                - result.error: Error info (if errored)

        Raises:
            Exception if batch is not complete
        """
        status = self.get_batch_status(batch_id)
        if status['status'] != 'ended':
            raise Exception(f"Batch not complete: {status['status']}")

        return self.client.beta.messages.batches.results(batch_id)

    def find_batch_dir(self, batch_id: str) -> Optional[Path]:
        """
        Find local batch directory by batch API ID.

        Args:
            batch_id: Batch API ID

        Returns:
            Path to batch directory, or None if not found
        """
        if not self.batches_dir or not self.batches_dir.exists():
            return None

        for batch_dir in self.batches_dir.iterdir():
            if not batch_dir.is_dir():
                continue
            info_file = batch_dir / 'batch_info.json'
            if info_file.exists():
                with open(info_file) as f:
                    info = json.load(f)
                if info.get('batch_api_id') == batch_id:
                    return batch_dir

        return None

    def load_requests(self, batch_id: str) -> dict:
        """
        Load original requests for a batch (for Langfuse logging).

        Uses the batch_mapping.json index for fast lookup, with fallback to
        directory scanning via find_batch_dir().

        Args:
            batch_id: Batch API ID (e.g., 'msgbatch_xxx')

        Returns:
            Dict mapping custom_id -> request dict, or empty dict if not found
        """
        if not self.batches_dir:
            return {}

        # Try fast lookup via mapping file
        mapping_file = self.batches_dir / 'batch_mapping.json'
        batch_dir = None

        if mapping_file.exists():
            try:
                mapping = json.loads(mapping_file.read_text())
                batch_dir_str = mapping.get(batch_id)
                if batch_dir_str:
                    batch_dir = Path(batch_dir_str)
            except (json.JSONDecodeError, IOError) as e:
                logger.warning("Failed to read batch_mapping.json: %s", e)

        # Fallback to directory scanning
        if batch_dir is None:
            batch_dir = self.find_batch_dir(batch_id)

        if batch_dir is None:
            return {}

        # Load requests file
        requests_file = batch_dir / 'requests.json'
        if not requests_file.exists():
            return {}

        try:
            return json.loads(requests_file.read_text())
        except (json.JSONDecodeError, IOError) as e:
            logger.warning("Failed to read requests file %s: %s", requests_file, e)
            return {}

    def log_error(self, batch_dir: Path, custom_id: str, error_type: str, message: str):
        """
        Log an error to the batch's error log file.

        Args:
            batch_dir: Path to batch directory
            custom_id: Custom ID of the failed request
            error_type: Type of error (e.g., 'ERROR', 'EXPIRED', 'TRUNCATED')
            message: Error message
        """
        errors_file = batch_dir / 'errors.log'
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with open(errors_file, 'a') as f:
            f.write(f"{timestamp} | {custom_id} | {error_type} | {message}\n")


def parse_batch_result_tool_use(result, response_format: Type[BaseModel]) -> Optional[BaseModel]:
    """
    Parse a batch result's tool_use content into a Pydantic model.

    Args:
        result: A batch result object (from BatchManager.get_batch_results)
        response_format: Pydantic model class to parse into

    Returns:
        Parsed Pydantic model, or None if parsing fails
    """
    if result.result.type != 'succeeded':
        return None

    message = result.result.message

    # Find tool_use block
    tool_use = None
    for block in message.content:
        if block.type == 'tool_use':
            tool_use = block
            break

    if not tool_use:
        return None

    # Parse input
    input_data = tool_use.input
    if isinstance(input_data, str):
        input_data = json.loads(input_data)

    # Pre-parse any stringified JSON values (batch API sometimes returns
    # nested structures like arrays/objects as JSON strings)
    if isinstance(input_data, dict):
        for key, val in input_data.items():
            if isinstance(val, str) and val.strip().startswith(('[', '{')):
                try:
                    input_data[key] = json.loads(val)
                except json.JSONDecodeError:
                    logger.debug("Pre-parse: key '%s' starts with [/{ but is not valid JSON: %.100s", key, val)

    return response_format.model_validate(input_data)


def _parse_cached_response(response_body: dict, output_class: Type[BaseModel]) -> Optional[BaseModel]:
    """Parse a cached response body into a Pydantic model.

    Handles two cache formats:
    - {"tool_use_input": {...}} — stored from realtime responses
    - {"content": [...]} — stored from batch message dicts
    """
    from pydantic import ValidationError

    try:
        # Format 1: direct tool_use input (from realtime cache)
        if "tool_use_input" in response_body:
            return output_class.model_validate(response_body["tool_use_input"])

        # Format 2: full message dict (from batch cache)
        content = response_body.get("content", [])
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                return output_class.model_validate(block.get("input", {}))

        return None
    except (ValidationError, json.JSONDecodeError) as e:
        logger.warning("Cache parse error: %s", e)
        return None


def _message_to_dict(message) -> dict:
    """Convert an Anthropic message object to a JSON-serializable dict for caching."""
    content = []
    for block in message.content:
        if block.type == "tool_use":
            content.append({
                "type": "tool_use",
                "id": block.id,
                "name": block.name,
                "input": block.input,
            })
        elif block.type == "text":
            content.append({
                "type": "text",
                "text": block.text,
            })
    return {
        "content": content,
        "model": message.model,
        "stop_reason": message.stop_reason,
        "role": message.role,
    }


def extract_request_params(request: dict) -> tuple[str, str]:
    """Extract (user_prompt, system) from a batch-formatted request dict."""
    params = request.get("params", request.get("body", {}))
    messages = params.get("messages", [])
    user_prompt = messages[0]["content"] if messages else ""

    system_raw = params.get("system", "")
    if isinstance(system_raw, list) and system_raw:
        system = system_raw[0].get("text", "")
    else:
        system = system_raw

    return user_prompt, system


def run_batch_tier(
    batch_requests: list[dict],
    id_map: dict[str, int],
    units: list,
    output_class: Type[BaseModel],
    output_attr: str,
    batch_id_attr: str,
    success_state,
    batch_name: str,
    get_unit_id: Callable = None,
    manager: BatchManager | None = None,
    cache: "CacheManager | None" = None,
    cache_pipeline: str | None = None,
    cache_tier: int | None = None,
    error_state=None,
) -> str:
    """Submit batch, poll, parse results into units. Returns batch_id.

    When cache is provided:
    - Hash each request and check cache in bulk
    - Submit only uncached requests to Anthropic
    - Store new responses in cache after results
    - Merge cached + fresh results

    Args:
        error_state: Optional state to assign to units whose results fail to parse.
                     If None, parse failures are silently skipped.
    """
    if get_unit_id is None:
        get_unit_id = lambda u: u.document_id

    if manager is None:
        manager = BatchManager()

    # --- Cache: split into cached and uncached ---
    cached_results: dict[str, dict] = {}  # custom_id -> response_body
    uncached_requests = batch_requests
    request_hashes: dict[str, str] = {}  # custom_id -> hash

    if cache and cache.enabled:
        # Compute hashes for all requests
        for req in batch_requests:
            h = cache.compute_hash(req["params"])
            request_hashes[req["custom_id"]] = h

        # Bulk lookup
        all_hashes = list(request_hashes.values())
        hash_to_response = cache.lookup_batch(all_hashes)

        # Split
        hash_to_custom_ids = {}
        for cid, h in request_hashes.items():
            hash_to_custom_ids.setdefault(h, []).append(cid)

        cached_custom_ids = set()
        for h, resp in hash_to_response.items():
            for cid in hash_to_custom_ids.get(h, []):
                cached_results[cid] = resp
                cached_custom_ids.add(cid)

        uncached_requests = [r for r in batch_requests if r["custom_id"] not in cached_custom_ids]

        if cached_results:
            print(f"  Cache: {len(cached_results)} hits, {len(uncached_requests)} to submit")

    # --- Process cached results ---
    unit_by_id = {get_unit_id(u): u for u in units}
    for custom_id, response_body in cached_results.items():
        parsed = _parse_cached_response(response_body, output_class)
        if parsed:
            doc_id = id_map.get(custom_id)
            if doc_id and doc_id in unit_by_id:
                unit = unit_by_id[doc_id]
                setattr(unit, output_attr, parsed)
                setattr(unit, batch_id_attr, "cache")
                unit.state = success_state

    # --- Submit uncached requests ---
    if not uncached_requests:
        print(f"  All {len(batch_requests)} requests served from cache")
        return "cache"

    # Check for a resumable batch (submitted but polling died before import)
    batch_id = manager.find_resumable_batch(batch_name, expected_count=len(uncached_requests),
                                            requests=uncached_requests)
    if batch_id:
        print(f"  Resuming existing batch {batch_id} instead of re-submitting")
    else:
        batch_id = manager.submit_batch(uncached_requests, batch_name=batch_name)

    manager.poll_until_complete(batch_id)

    # --- Process fresh results and store in cache ---
    cache_entries = []
    parse_errors = 0
    for result in manager.get_batch_results(batch_id):
        try:
            parsed = parse_batch_result_tool_use(result, output_class)
        except Exception as e:
            parse_errors += 1
            logger.warning("Failed to parse result for %s: %s", result.custom_id, e)
            parsed = None
        if parsed:
            doc_id = id_map.get(result.custom_id)
            if doc_id and doc_id in unit_by_id:
                unit = unit_by_id[doc_id]
                setattr(unit, output_attr, parsed)
                setattr(unit, batch_id_attr, batch_id)
                unit.state = success_state

            # Store in cache
            if cache and cache.enabled and result.result.type == "succeeded":
                custom_id = result.custom_id
                h = request_hashes.get(custom_id)
                if h:
                    # Find original request for this custom_id
                    orig_req = next((r for r in uncached_requests if r["custom_id"] == custom_id), None)
                    if orig_req:
                        msg = result.result.message
                        usage = {
                            "input_tokens": getattr(msg.usage, "input_tokens", 0) if msg.usage else 0,
                            "output_tokens": getattr(msg.usage, "output_tokens", 0) if msg.usage else 0,
                            "cache_read_tokens": getattr(msg.usage, "cache_read_input_tokens", 0) if msg.usage else 0,
                            "cache_write_tokens": getattr(msg.usage, "cache_creation_input_tokens", 0) if msg.usage else 0,
                        }
                        response_body = _message_to_dict(msg)
                        cache_entries.append({
                            "request_hash": h,
                            "model": orig_req["params"].get("model", DEFAULT_MODEL),
                            "request_body": orig_req["params"],
                            "response_body": response_body,
                            "usage": usage,
                            "pipeline": cache_pipeline,
                            "tier": cache_tier,
                            "document_id": doc_id,
                        })
        elif error_state is not None:
            # Mark units with unparseable results as errors
            doc_id = id_map.get(result.custom_id)
            if doc_id and doc_id in unit_by_id:
                unit = unit_by_id[doc_id]
                unit.state = error_state

    if cache_entries:
        cache.store_batch(cache_entries)
        print(f"  Cache: stored {len(cache_entries)} new responses")

    if parse_errors:
        print(f"  WARNING: {parse_errors} result(s) failed to parse and were skipped")

    return batch_id


def run_realtime_tier(
    batch_requests: list[dict],
    id_map: dict[str, int],
    units: list,
    output_class: Type[BaseModel],
    output_attr: str,
    batch_id_attr: str,
    success_state,
    error_state,
    tier_name: str,
    model: str,
    get_unit_id: Callable = None,
    get_unit_label: Callable = None,
    cache: "CacheManager | None" = None,
    cache_pipeline: str | None = None,
    cache_tier: int | None = None,
) -> None:
    """Run batch-formatted requests one-by-one via the realtime API.

    When cache is provided, checks cache before each API call and stores after.
    """
    if get_unit_id is None:
        get_unit_id = lambda u: u.document_id

    if get_unit_label is None:
        get_unit_label = lambda u: str(get_unit_id(u))

    async def _run():
        client = anthropic.AsyncAnthropic()
        unit_by_id = {get_unit_id(u): u for u in units}
        total = len(batch_requests)
        cache_hit_count = 0

        for i, request in enumerate(batch_requests):
            custom_id = request["custom_id"]
            doc_id = id_map.get(custom_id)
            if not doc_id or doc_id not in unit_by_id:
                continue

            unit = unit_by_id[doc_id]
            label = get_unit_label(unit)

            print(f"  [{i+1}/{total}] {label}...", end="", flush=True)

            # --- Cache check ---
            if cache and cache.enabled:
                request_hash = cache.compute_hash(request["params"])
                cached = cache.lookup(request_hash)
                if cached:
                    parsed = _parse_cached_response(cached, output_class)
                    if parsed:
                        setattr(unit, output_attr, parsed)
                        setattr(unit, batch_id_attr, "cache")
                        unit.state = success_state
                        cache_hit_count += 1
                        print(f" CACHE HIT")
                        continue

            user_prompt, system = extract_request_params(request)
            start = time.time()

            try:
                result, usage = await call_llm_parse_async(
                    client=client,
                    prompt=user_prompt,
                    response_format=output_class,
                    system=system,
                    model=model,
                    max_tokens=64000,
                )

                elapsed = time.time() - start

                if result:
                    setattr(unit, output_attr, result)
                    setattr(unit, batch_id_attr, "realtime")
                    unit.state = success_state
                    tokens = usage.get("input_tokens", 0) + usage.get("output_tokens", 0)
                    print(f" OK ({elapsed:.1f}s, {tokens} tokens)")

                    # Store in cache
                    if cache and cache.enabled:
                        response_body = {"tool_use_input": result.model_dump()}
                        cache.store(
                            request_hash=request_hash,
                            request_body=request["params"],
                            response_body=response_body,
                            model=model,
                            usage=usage,
                            pipeline=cache_pipeline,
                            tier=cache_tier,
                            document_id=doc_id,
                        )
                else:
                    unit.state = error_state
                    unit.error = f"{tier_name} returned None"
                    print(f" FAILED (no result, {elapsed:.1f}s)")

            except Exception as e:
                elapsed = time.time() - start
                unit.state = error_state
                unit.error = str(e)[:200]
                print(f" ERROR ({elapsed:.1f}s): {str(e)[:80]}")

        if cache_hit_count > 0:
            print(f"  Cache: {cache_hit_count}/{total} served from cache")

    asyncio.run(_run())
