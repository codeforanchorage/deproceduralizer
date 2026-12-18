"""
Backend configuration with centralized path management.

All paths are relative to the project root to ensure consistency
across all Python scripts regardless of where they're run from.
"""
from pathlib import Path

# Base directories
BACKEND_DIR = Path(__file__).parent
PROJECT_ROOT = BACKEND_DIR.parent
DATA_DIR = PROJECT_ROOT / 'data'
FRONTEND_DIR = PROJECT_ROOT / 'frontend'

# Data paths
INDIVIDUAL_REGULATIONS_DIR = DATA_DIR / 'individual_regulations'
SCRAPED_DATA_DIR = DATA_DIR / 'scraped_data'
RAW_DATA_DIR = DATA_DIR / 'raw'
OUTPUTS_DIR = DATA_DIR / 'outputs'

# Frontend paths
WEB_PUBLIC_DIR = FRONTEND_DIR / 'apps' / 'web' / 'public'

# Common data files - New York
NY_REGULATIONS_CACHE_FILE = DATA_DIR / 'ny_regulations_from_cache.json'
NY_REGULATIONS_COMPLETE_FILE = DATA_DIR / 'ny_regulations_complete.json'

# Common data files - New Jersey Regulations
NJ_SCRAPED_DATA_DIR = DATA_DIR / 'nj_scraped_data'
NJ_INDIVIDUAL_REGULATIONS_DIR = DATA_DIR / 'nj_individual_regulations'
NJ_REGULATIONS_CACHE_FILE = DATA_DIR / 'nj_regulations_from_cache.json'
NJ_REGULATIONS_COMPLETE_FILE = DATA_DIR / 'nj_regulations_complete.json'

# Common data files - Alaska Regulations (Alaska Administrative Code)
AK_SCRAPED_DATA_DIR = DATA_DIR / 'ak_scraped_data'
AK_INDIVIDUAL_REGULATIONS_DIR = DATA_DIR / 'ak_individual_regulations'
AK_REGULATIONS_CACHE_FILE = DATA_DIR / 'ak_regulations_from_cache.json'
AK_REGULATIONS_COMPLETE_FILE = DATA_DIR / 'ak_regulations_complete.json'

# Common data files - Alaska Statutes
# akleg.gov refuses automated clients, so the statutes are read from a local
# snapshot (law.sqlite from the alaska-leg-mcp project). Override the location
# with --snapshot or $AK_LAW_SNAPSHOT.
AK_LAW_SNAPSHOT_FILE = DATA_DIR / 'ak_law' / 'law.sqlite'
AK_STATUTES_COMPLETE_FILE = DATA_DIR / 'ak_statutes_complete.json'

# Common data files - Municipality of Anchorage (Charter, Municipal Code, Code of
# Regulations), fetched from the eCode360 API by anc_code_loader.py. The raw API
# responses are cached under ANC_ECODE_CACHE_DIR so a re-run fetches nothing twice.
ANC_ECODE_CACHE_DIR = DATA_DIR / 'anc_ecode_cache'
ANC_REGULATIONS_COMPLETE_FILE = DATA_DIR / 'anc_code_complete.json'
ANC_CHARTER_COMPLETE_FILE = DATA_DIR / 'anc_charter_complete.json'

# Common data files - New Jersey Statutes
NJ_STATUTES_INPUT_FILE = PROJECT_ROOT / 'STATUTES-TEXT' / 'STATUTES.TXT'
NJ_STATUTES_OUTPUT_DIR = DATA_DIR / 'nj_statutes'
NJ_STATUTES_INDIVIDUAL_DIR = NJ_STATUTES_OUTPUT_DIR / 'individual'
NJ_STATUTES_COMPLETE_FILE = DATA_DIR / 'nj_statutes_complete.json'

# Common data files - New York Statutes (OpenLegislation API)
NY_STATUTES_OUTPUT_DIR = DATA_DIR / 'ny_statutes'
NY_STATUTES_TREES_DIR = NY_STATUTES_OUTPUT_DIR / 'trees'
NY_STATUTES_SECTIONS_DIR = NY_STATUTES_OUTPUT_DIR / 'sections'
NY_STATUTES_INDIVIDUAL_DIR = NY_STATUTES_OUTPUT_DIR / 'individual'
NY_STATUTES_COMPLETE_FILE = DATA_DIR / 'ny_statutes_complete.json'

# Common data files - NYC Statutes (Charter + Administrative Code)
NYC_HTML_FILE = PROJECT_ROOT / 'newyorkcity-ny-1.html'
NYC_STATUTES_OUTPUT_DIR = DATA_DIR / 'nyc_statutes'
NYC_STATUTES_COMPLETE_FILE = DATA_DIR / 'nyc_statutes_complete.json'

# Common data files - RCNY (Rules of the City of New York)
RCNY_XML_DIR = DATA_DIR / 'rcny_xml' / 'XML'
RCNY_DATA_DIR = DATA_DIR / 'rcny'
RCNY_REGULATIONS_COMPLETE_FILE = DATA_DIR / 'rcny_regulations_complete.json'

# Common data files - NYC Health Code
NYC_HEALTH_CODE_HTML_FILE = PROJECT_ROOT / 'newyorkcity-ny-1_health.html'
NYC_HEALTH_CODE_COMPLETE_FILE = DATA_DIR / 'nyc_health_code_complete.json'


# Hierarchy level ordering per state (bottom-up, excluding 'section').
# Sections are always summarized first, then these levels in order.
# Only levels present in the data for a given title are used.
HIERARCHY_ORDER = {
    # NYCRR: section → subpart → part → article → subchapter → chapter → title
    "NY": ["subpart", "part", "article", "subchapter", "chapter", "subtitle", "title"],
    # NJAC: section → part → subchapter → chapter → title
    "NJ": ["part", "subchapter", "chapter", "subtitle", "title"],
    # RCNY: section → chapter → title
    "NYC": ["chapter", "title"],
    # AAC: section → article → chapter → part → title
    "AK": ["article", "chapter", "part", "title"],
    # AMC/AMCR: section → article → chapter → title (AMC titles 1-29 and AMCR
    # titles R2-R25 are both top level, told apart by amc_code)
    "ANC": ["article", "chapter", "title"],
}


def ensure_data_dirs():
    """Create data directories if they don't exist."""
    for dir_path in [DATA_DIR, INDIVIDUAL_REGULATIONS_DIR, SCRAPED_DATA_DIR, OUTPUTS_DIR,
                     NJ_SCRAPED_DATA_DIR, NJ_INDIVIDUAL_REGULATIONS_DIR,
                     AK_SCRAPED_DATA_DIR, AK_INDIVIDUAL_REGULATIONS_DIR,
                     NJ_STATUTES_OUTPUT_DIR, NJ_STATUTES_INDIVIDUAL_DIR,
                     NY_STATUTES_OUTPUT_DIR, NY_STATUTES_TREES_DIR,
                     NY_STATUTES_SECTIONS_DIR, NY_STATUTES_INDIVIDUAL_DIR,
                     NYC_STATUTES_OUTPUT_DIR, RCNY_DATA_DIR]:
        dir_path.mkdir(parents=True, exist_ok=True)
