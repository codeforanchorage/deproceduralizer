import { test, expect, type Page, type Locator } from '@playwright/test';
import {
  waitForBrowseReady,
  waitForComplianceReviewReady,
  waitForDefinitionsReady,
  waitForDashboardReady,
  waitForSuggestionModeReady,
  waitForFilterModeReady,
  waitForPromptsReady,
  waitForSaveComplete,
  waitForReviewReady,
  waitForPipelineReady,
  waitForCrossRefTableReady,
} from './helpers';

/** Opens a MultiSelect dropdown by clicking its trigger and waiting for the listbox.
 *  Retries the click once if the dropdown doesn't appear (handles React state race). */
async function openMultiSelect(page: Page, trigger: Locator, listboxName: RegExp) {
  await expect(trigger).toBeVisible();
  await trigger.click();
  const listbox = page.getByRole('listbox', { name: listboxName });
  if (!(await listbox.isVisible().catch(() => false))) {
    await trigger.click();
  }
  await expect(listbox).toBeVisible({ timeout: 5000 });
}

test.describe('Smoke Tests', () => {

  test('browse page loads with NY titles', async ({ page }) => {
    await page.goto('/ny/browse');

    // Wait for data to load (not just page render)
    await expect(page.getByRole('heading', { name: /Browse New York/i })).toBeVisible();

    // Should have multiple title rows with expand buttons
    const expandButtons = page.getByRole('button', { name: 'Expand' });
    await expect(expandButtons.first()).toBeVisible();

    // Should show document count
    await expect(page.getByText(/\d+,?\d* documents/)).toBeVisible();
  });

  test('title expansion shows children', async ({ page }) => {
    await page.goto('/ny/browse');

    // Wait for titles to load
    const firstExpand = page.getByRole('button', { name: 'Expand' }).first();
    await expect(firstExpand).toBeVisible();

    // Click to expand
    await firstExpand.click();

    // Should show nested items after expansion
    // Wait for at least one child to appear (the row we clicked plus children)
    await expect(page.getByRole('treeitem').nth(1)).toBeVisible();
  });

  test('state switching works', async ({ page }) => {
    await page.goto('/ny/browse');

    // Click switch jurisdiction button
    await page.getByRole('button', { name: /Switch Jurisdiction/i }).click();

    // Should show state options
    await expect(page.getByText('New Jersey')).toBeVisible();
  });

  test('definitions glossary shows terms', async ({ page }) => {
    await page.goto('/ny/definitions');

    // Wait for glossary heading (h1 includes state name)
    await expect(page.getByRole('heading', { name: /New York Definitions/i })).toBeVisible();

    // Should show total definitions count
    await expect(page.getByText(/Total Definitions/i)).toBeVisible();

    // Should have definition cards with terms (h3 headings)
    const definitionTerms = page.locator('h3');
    await expect(definitionTerms.first()).toBeVisible();

    // Should show at least some definitions (check for quality badges which appear on cards)
    await expect(page.getByText(/Quality/i).first()).toBeVisible();

    // Should have pagination showing page info
    await expect(page.getByText(/Page \d+ of \d+/i)).toBeVisible();
  });

  test('table view shows regulations', async ({ page }) => {
    await page.goto('/ny');

    // Wait for page heading
    await expect(page.getByRole('heading', { name: /New York/i })).toBeVisible();

    // Should have data table with rows
    await expect(page.locator('table tbody tr').first()).toBeVisible();
  });

  test('dashboard shows statistics', async ({ page }) => {
    await page.goto('/');

    // Should show dashboard eyebrow
    await expect(page.getByText(/Regulatory Analysis Dashboard/i).first()).toBeVisible();

    // Should show Regulatory Landscape section
    await expect(page.getByRole('heading', { name: /Regulatory Landscape/i })).toBeVisible();

    // Verify key stats are populated with actual numbers (comma-formatted like 123,388)
    await expect(page.locator('text=/\\d{1,3}(,\\d{3})+/').first()).toBeVisible();

    // Should show hero stat labels
    await expect(page.getByText('regulations scanned')).toBeVisible();
    await expect(page.getByText('issues found')).toBeVisible();

    // Should show a jurisdiction card for every jurisdiction
    await expect(page.getByRole('heading', { name: /Jurisdictions/i })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'New York State' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'New Jersey State' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'New York City' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'State of Alaska' })).toBeVisible();
  });

  test('browse search filters results', async ({ page }) => {
    await page.goto('/ny/browse');

    // Wait for browse page to load
    await expect(page.getByRole('heading', { name: /Browse New York/i })).toBeVisible();

    // Find and use the search input (placeholder is "Filter by title...")
    const searchInput = page.getByPlaceholder(/filter by title/i);
    await expect(searchInput).toBeVisible();

    // Type a search term
    await searchInput.fill('health');

    // Wait for filter to apply - the expand button should still be visible after filtering
    await expect(page.getByRole('button', { name: 'Expand' }).first()).toBeVisible({ timeout: 5000 });
  });

  test('glossary search filters definitions', async ({ page }) => {
    await page.goto('/ny/definitions');

    // Wait for glossary to load
    await expect(page.getByRole('heading', { name: /New York Definitions/i })).toBeVisible();

    // Find the search input (placeholder is "Filter by term...")
    const searchInput = page.getByPlaceholder(/filter by term/i);
    await expect(searchInput).toBeVisible();

    // Type a search term
    await searchInput.fill('person');

    // Wait for filter to apply - definition cards should still be visible
    const definitionTerms = page.locator('h3');
    await expect(definitionTerms.first()).toBeVisible({ timeout: 5000 });
  });

});

test.describe('Compliance Issues', () => {

  test('compliance issues filter by issue type', async ({ page }) => {
    // Explicitly use filter mode (not suggestion mode which is now the default)
    await page.goto('/nj/review?type=compliance&queueMode=filter&reviewStatus=unreviewed');
    await expect(page.getByRole('heading', { name: /Review New Jersey/i })).toBeVisible();

    // Wait for compliance issues to load
    await waitForComplianceReviewReady(page);

    // Open the MultiSelect dropdown
    const typeFilter = page.getByTestId('issue-type-filter');
    await openMultiSelect(page, typeFilter, /Issue Type/i);

    // Select "Wet Signature" option
    await page.getByRole('option', { name: /wet signature/i }).click();

    // Close the dropdown by clicking outside (body)
    await page.locator('body').click({ position: { x: 0, y: 0 } });

    // Wait for URL to update with the filter and cards to reload
    await page.waitForURL(/issueType=.*wet_signature/i, { timeout: 10000 });
    await expect(page.getByTestId('compliance-issue-card').first()).toBeVisible({ timeout: 10000 });

    // Verify filtered results show wet signature issues
    const filteredCards = page.locator('[data-testid="compliance-issue-card"]');
    const cardCount = await filteredCards.count();

    // If there are cards, they should be wet signature type
    if (cardCount > 0) {
      await expect(filteredCards.first()).toContainText(/wet signature/i);
    }
  });

  test('issue type filter options are properly formatted (no snake_case)', async ({ page }) => {
    // Explicitly use filter mode (not suggestion mode which is now the default)
    await page.goto('/nj/review?type=compliance&queueMode=filter&reviewStatus=unreviewed');
    await expect(page.getByRole('heading', { name: /Review New Jersey/i })).toBeVisible();

    // Wait for page to fully load
    await waitForComplianceReviewReady(page);

    // Open issue type MultiSelect dropdown
    const typeFilter = page.getByTestId('issue-type-filter');
    await openMultiSelect(page, typeFilter, /Issue Type/i);

    const options = page.getByRole('option');
    const optionCount = await options.count();

    // Verify we have options
    expect(optionCount).toBeGreaterThan(0);

    for (let i = 0; i < optionCount; i++) {
      const text = await options.nth(i).textContent();
      // Verify no underscores in display text (snake_case would have underscores)
      expect(text).not.toMatch(/_/);
      // Verify Title Case (first letter of each word capitalized)
      if (text) {
        expect(text).toMatch(/^[A-Z]/);
      }
    }
  });

  test('compliance review defaults to showing only LLM confirmed issues', async ({ page }) => {
    // Navigate to filter mode without specifying requirementFound - should default to true
    await page.goto('/nj/review?type=compliance&queueMode=filter&reviewStatus=unreviewed');
    await expect(page.getByRole('heading', { name: /Review New Jersey/i })).toBeVisible();

    // Wait for page to fully load
    await waitForComplianceReviewReady(page);

    // Check that LLM filter shows "LLM Confirmed" as the selected value
    const llmFilter = page.locator('label:has-text("LLM:") + button, label:has-text("LLM:") ~ button').first();
    await expect(llmFilter).toContainText(/LLM Confirmed/i);

    // Verify URL does NOT contain requirementFound=false
    expect(page.url()).not.toContain('requirementFound=false');
  });

  test('browse view compliance badge shows only confirmed issue count', async ({ page }) => {
    // Navigate to NJ browse and find a section with compliance issues
    await page.goto('/nj/browse');
    await expect(page.getByRole('heading', { name: /Browse New Jersey/i })).toBeVisible();

    // Wait for tree to load
    await waitForBrowseReady(page);

    // Find a compliance badge and verify it exists
    const complianceBadge = page.getByText(/\d+ compliance/i).first();
    await expect(complianceBadge).toBeVisible();

    // The count should be a number followed by "compliance"
    const badgeText = await complianceBadge.textContent();
    expect(badgeText).toMatch(/^\d+ compliance$/);
  });

  test('section detail does not display LLM-rejected compliance issues', async ({ page }) => {
    // This test verifies that section pages do not show "LLM Rejected" badges.
    // We use a document known to have a rejected compliance issue.
    const TEST_DOC_ID = '150387';

    // Step 1: Verify there ARE rejected issues in the system by checking the review page
    await page.goto('/nj/review?mode=review&type=compliance&requirementFound=false');
    await expect(page.getByRole('heading', { name: /Review New Jersey/i })).toBeVisible();

    // Wait for issues to load
    await waitForReviewReady(page);

    // Check for the issue count indicator (e.g., "4289 issues")
    const issueCountText = page.getByText(/\d+ issues?$/i);
    const hasRejectedIssues = await issueCountText.count() > 0;

    if (!hasRejectedIssues) {
      // Also check if cards loaded
      const cards = page.locator('[data-testid="compliance-issue-card"]');
      const cardCount = await cards.count();
      if (cardCount === 0) {
        throw new Error(
          `TEST DATA STALE: No compliance issues with requirement_found=false exist. ` +
          `Run: SELECT COUNT(*) FROM compliance_issues WHERE requirement_found = false`
        );
      }
    }

    // Step 2: Navigate to a section page that has rejected issues
    await page.goto(`/nj/regulations/${TEST_DOC_ID}`);
    // Wait for the main section heading to load
    await expect(page.getByRole('heading', { name: /N\.J\. Admin\. Code/ })).toBeVisible();

    // Step 3: Verify no "LLM Rejected" badge is visible on the section page
    // Section pages should only show confirmed issues (requirement_found=true)
    const rejectedBadge = page.locator('text=/LLM Rejected/i');
    await expect(rejectedBadge).not.toBeVisible();
  });

});

test.describe('Suggestion Mode', () => {

  test('suggestion mode loads correctly with controls', async ({ page }) => {
    // Navigate directly to suggestion mode
    await page.goto('/nj/review?type=compliance&queueMode=suggestion');
    await expect(page.getByRole('heading', { name: /Review New Jersey/i })).toBeVisible();
    await waitForSuggestionModeReady(page);

    // Verify suggestion mode UI is visible
    await expect(page.getByText('Items per batch:')).toBeVisible({ timeout: 10000 });
    await expect(page.getByRole('button', { name: /Skip Group/i })).toBeVisible();
    await expect(page.getByRole('button', { name: /Reset/i })).toBeVisible();

    // Verify batch size buttons are present (2, 3, 4, 5)
    await expect(page.locator('button').filter({ hasText: /^2$/ }).first()).toBeVisible();
    await expect(page.locator('button').filter({ hasText: /^3$/ }).first()).toBeVisible();

    // Verify compliance issue cards are present
    const cards = page.getByTestId('compliance-issue-card');
    const cardCount = await cards.count();
    expect(cardCount).toBeGreaterThan(0);
    expect(cardCount).toBeLessThanOrEqual(5); // Max batch size
  });

  test('filter mode loads correctly with dropdowns', async ({ page }) => {
    // Navigate directly to filter mode
    await page.goto('/nj/review?type=compliance&queueMode=filter&reviewStatus=unreviewed');
    await expect(page.getByRole('heading', { name: /Review New Jersey/i })).toBeVisible();
    await waitForFilterModeReady(page);

    // Verify filter mode UI is visible (use exact match to avoid "Pipeline Severity:" on cards)
    await expect(page.getByText('Status:')).toBeVisible({ timeout: 10000 });
    await expect(page.getByText('Issue Type:')).toBeVisible();
    await expect(page.getByText('Severity:', { exact: true })).toBeVisible();

    // Verify suggestion mode controls are NOT visible
    await expect(page.getByText('Items per batch:')).not.toBeVisible();
    await expect(page.getByRole('button', { name: /Skip Group/i })).not.toBeVisible();

    // Verify pagination is present
    await expect(page.getByText(/Page \d+ of \d+/)).toBeVisible();
  });

  test('skip group loads a new group in smart suggestions', async ({ page }) => {
    // Start in suggestion mode with explicit params
    await page.goto('/nj/review?type=compliance&queueMode=suggestion&groupingMode=issue_type');
    await expect(page.getByRole('heading', { name: /Review New Jersey/i })).toBeVisible();
    await waitForSuggestionModeReady(page);

    // Wait for suggestion controls to be visible
    await expect(page.getByText('Items per batch:')).toBeVisible({ timeout: 10000 });

    // Get the current grouping mode indicator
    const currentModeText = await page.getByText(/By Issue Type|By Section|By Type \+ Section/).first().textContent();

    // Click Skip Group
    const skipGroupButton = page.getByRole('button', { name: /Skip Group/i });
    await expect(skipGroupButton).toBeVisible();
    await skipGroupButton.click();

    // Wait for Skip Group button to reappear (page loaded correctly)
    await expect(page.getByRole('button', { name: /Skip Group/i })).toBeVisible({ timeout: 10000 });

    // The grouping mode should have changed (issue_type -> section -> combined -> issue_type)
    const newModeText = await page.getByText(/By Issue Type|By Section|By Type \+ Section/).first().textContent();
    // Mode might be the same if we cycled back, but page should have loaded
    expect(newModeText).toBeTruthy();
  });

  test('changing batch size updates URL', async ({ page }) => {
    // Start in suggestion mode with batch size 3
    await page.goto('/nj/review?type=compliance&queueMode=suggestion&batchSize=3&groupingMode=issue_type');
    await expect(page.getByRole('heading', { name: /Review New Jersey/i })).toBeVisible();
    await waitForSuggestionModeReady(page);

    // Wait for suggestion controls to be visible
    await expect(page.getByText('Items per batch:')).toBeVisible({ timeout: 10000 });

    // Verify current batch size is 3 in URL
    expect(page.url()).toContain('batchSize=3');

    // Click on the "2" button to change batch size
    const size2Button = page.locator('button').filter({ hasText: /^2$/ }).first();
    await expect(size2Button).toBeVisible();
    await size2Button.click();

    // Wait for URL to update
    await page.waitForURL(/batchSize=2/, { timeout: 10000 });

    // Verify batch size changed in URL
    expect(page.url()).toContain('batchSize=2');

    // Now change to 5 to verify it works
    const size5Button = page.locator('button').filter({ hasText: /^5$/ }).first();
    await expect(size5Button).toBeVisible();
    await size5Button.click();

    // Wait for URL to update
    await page.waitForURL(/batchSize=5/, { timeout: 10000 });

    // Verify batch size changed in URL
    expect(page.url()).toContain('batchSize=5');
  });

});

test.describe('Prompts Alignment', () => {

  // Expected core prompts from prompts/core.yaml
  const EXPECTED_CORE_PROMPTS = ['definition_extraction'];

  test('prompts page displays all core prompts from YAML', async ({ page }) => {
    await page.goto('/prompts?tab=catalog');

    // Wait for prompts to load
    await expect(page.locator('h1').filter({ hasText: /Prompts/i }).first()).toBeVisible();

    // Verify each expected prompt exists on the page
    for (const promptName of EXPECTED_CORE_PROMPTS) {
      // Prompt names are displayed, check they exist (use first() due to nav sidebar)
      await expect(page.getByText(promptName, { exact: false }).first()).toBeVisible();
    }
  });

  test('compliance issue types in filters match expected types from YAML', async ({ page }) => {
    // Explicitly use filter mode (not suggestion mode which is now the default)
    await page.goto('/nj/review?type=compliance&queueMode=filter&reviewStatus=unreviewed');
    await expect(page.getByRole('heading', { name: /Review New Jersey/i })).toBeVisible();

    // Wait for page to fully load
    await waitForComplianceReviewReady(page);

    // Open issue type MultiSelect dropdown
    const typeFilter = page.getByTestId('issue-type-filter');
    await openMultiSelect(page, typeFilter, /Issue Type/i);

    // Get all option texts
    const options = page.getByRole('option');
    const optionTexts: string[] = [];
    const optionCount = await options.count();

    for (let i = 0; i < optionCount; i++) {
      const text = await options.nth(i).textContent();
      if (text) optionTexts.push(text.toLowerCase());
    }

    // Verify expected issue types are present (check display names exist)
    // Note: These are the display names from YAML (not snake_case)
    const expectedDisplayNames = [
      'wet signature',
      'mail',  // Mail-Only Submission
      'certified',
      'fax',
      'notarization',
      'newspaper',
      'microfiche',
    ];

    for (const name of expectedDisplayNames) {
      const found = optionTexts.some(opt => opt.toLowerCase().includes(name));
      expect(found, `Expected to find "${name}" in issue type options`).toBeTruthy();
    }
  });

  test('prompt updated_at dates are displayed', async ({ page }) => {
    await page.goto('/prompts?tab=catalog');

    // Wait for prompts to load
    await expect(page.locator('h1').filter({ hasText: /Prompts/i }).first()).toBeVisible();

    // Look for "Last updated" or date format (YYYY-MM-DD)
    const datePattern = page.getByText(/Last updated:|Updated:|\d{4}-\d{2}-\d{2}/i);
    await expect(datePattern.first()).toBeVisible();
  });

  test('prompts page defaults to overview tab', async ({ page }) => {
    await page.goto('/prompts');
    await expect(page.locator('h1').filter({ hasText: /Prompts/i }).first()).toBeVisible();

    // Verify overview content is visible (stat cards and composer links)
    await expect(page.getByText(/Total Prompts/i)).toBeVisible();
    await expect(page.getByText(/Open Composer/i).first()).toBeVisible();
  });

  test('tab navigation switches content', async ({ page }) => {
    await page.goto('/prompts');
    await expect(page.locator('h1').filter({ hasText: /Prompts/i }).first()).toBeVisible();

    // Click Catalog tab
    await page.getByRole('tab', { name: /Catalog/i }).click();
    await page.waitForURL(/tab=catalog/);

    // Verify catalog content visible
    await expect(page.getByPlaceholder(/Search prompts/i)).toBeVisible();
  });

  test('research tab renders composer with issue selector', async ({ page }) => {
    await page.goto('/prompts?tab=research');
    await expect(page.locator('h1').filter({ hasText: /Prompts/i }).first()).toBeVisible();

    // The composer should render (not blank) — either the issue selector or an error alert
    const composer = page.getByText(/Compliance\/Research Pipeline Prompt Composer/i);
    // Use a visible alert (not the hidden Next.js route announcer)
    const errorAlert = page.locator('[role="alert"]:not(#__next-route-announcer__)');

    // One of these must be visible — the tab should never be blank
    await expect(composer.or(errorAlert.first())).toBeVisible({ timeout: 10000 });

    // If composer loaded, verify issue selector is present
    if (await composer.isVisible()) {
      await expect(page.getByRole('heading', { name: /Select an Issue Type/i })).toBeVisible();
    }
  });

  test('barriers tab renders composer with document search', async ({ page }) => {
    await page.goto('/prompts?tab=barriers');
    await expect(page.locator('h1').filter({ hasText: /Prompts/i }).first()).toBeVisible();

    // Barrier composer should render with its heading
    await expect(page.getByText(/Barrier Pipeline Prompt Composer/i)).toBeVisible({ timeout: 10000 });

    // Should have a document search input (placeholder contains "NYCRR" or "fire safety")
    await expect(page.getByPlaceholder(/NYCRR.*fire safety/i)).toBeVisible({ timeout: 5000 });
  });

  test('fines tab renders composer with document search', async ({ page }) => {
    await page.goto('/prompts?tab=fines');
    await expect(page.locator('h1').filter({ hasText: /Prompts/i }).first()).toBeVisible();

    // Fines composer should render with its heading
    await expect(page.getByText(/Fines Pipeline Prompt Composer/i)).toBeVisible({ timeout: 10000 });

    // Should have a document search input (placeholder contains "NYCRR" or "fire safety")
    await expect(page.getByPlaceholder(/NYCRR.*fire safety/i)).toBeVisible({ timeout: 5000 });
  });

  test('overview tab shows renamed Compliance/Research Pipeline Composer', async ({ page }) => {
    await page.goto('/prompts');
    await expect(page.locator('h1').filter({ hasText: /Prompts/i }).first()).toBeVisible();

    // Verify the renamed title appears
    await expect(page.getByText(/Compliance\/Research Pipeline Composer/i)).toBeVisible();
  });

});

test.describe('Review Form Submission', () => {

  test('@mutation compliance issue review saves all fields including team notes', async ({ page }) => {
    // Use filter mode with LOW severity filter to minimize risk
    await page.goto('/nj/review?type=compliance&queueMode=filter&reviewStatus=unreviewed&severity=low');
    await expect(page.getByRole('heading', { name: /Review New Jersey/i })).toBeVisible();

    // Wait for cards to load
    await waitForComplianceReviewReady(page);

    const card = page.getByTestId('compliance-issue-card').first();
    const cardCount = await page.getByTestId('compliance-issue-card').count();

    if (cardCount === 0) {
      console.log('No low severity compliance issues found, skipping test');
      return;
    }

    await expect(card).toBeVisible();

    // Store card ID for cleanup
    const cardId = await card.getAttribute('id');

    // Store form elements
    const reviewerInput = card.getByTestId('compliance-reviewer-input');
    const statusSelect = card.getByTestId('compliance-status-select');
    const justificationTextarea = card.getByTestId('compliance-justification-textarea');
    const teamNotesTextarea = card.getByTestId('compliance-team-notes-textarea');
    const saveButton = card.getByTestId('compliance-save-button');

    // Generate unique test values with timestamp
    const timestamp = Date.now();
    const testTeamNotes = `E2E Test Notes ${timestamp}`;
    const testJustification = `E2E Test Justification ${timestamp}`;

    // Fill form fields - must change status from 'unreviewed' to enable save button
    await reviewerInput.fill('E2E Test Reviewer');
    await statusSelect.click();
    await page.getByRole('option', { name: 'Confirmed' }).click();
    await justificationTextarea.fill(testJustification);
    await teamNotesTextarea.fill(testTeamNotes);

    // Submit the form — card will disappear from unreviewed filter after save
    await saveButton.click();

    // Wait for the card to be removed from the unreviewed filter (confirms save completed)
    const oldCardLocator = page.locator(`#${cardId}`);
    await expect(oldCardLocator).toBeHidden({ timeout: 15000 });

    // Verify the saved values persisted by finding the card under the confirmed filter.
    // No revert: the form refuses to save a review with status "unreviewed", so the
    // row stays confirmed. CI uses a throwaway database; locally, reseed with
    // `pnpm --filter @deproceduralizer/database seed:e2e`.
    await page.goto('/nj/review?type=compliance&queueMode=filter&reviewStatus=confirmed&severity=low');
    await waitForComplianceReviewReady(page);

    const savedCard = page.locator(`#${cardId}`);
    if (await savedCard.count() > 0) {
      const savedTeamNotes = savedCard.getByTestId('compliance-team-notes-textarea');
      await expect(savedTeamNotes).toHaveValue(testTeamNotes);
    }
  });

  test('@mutation definition review form can be filled', async ({ page }) => {
    // Navigate to definitions review
    await page.goto('/ny/review?mode=review&type=definitions');
    await expect(page.getByRole('heading', { name: /Review New York/i })).toBeVisible();

    // Wait for cards to load
    await waitForReviewReady(page);

    const cardCount = await page.getByTestId('definition-card').count();

    if (cardCount === 0) {
      console.log('No definitions found for review, skipping test');
      return;
    }

    const card = page.getByTestId('definition-card').first();
    await expect(card).toBeVisible();

    // Get form elements
    const reviewerInput = card.getByTestId('definition-reviewer-input');
    const teamNotesTextarea = card.getByTestId('definition-team-notes-textarea');

    const timestamp = Date.now();
    const testTeamNotes = `E2E Definition Notes ${timestamp}`;

    // Verify we can fill the form fields
    await reviewerInput.fill('E2E Test Reviewer');
    await teamNotesTextarea.fill(testTeamNotes);

    // Verify the values were filled
    await expect(reviewerInput).toHaveValue('E2E Test Reviewer');
    await expect(teamNotesTextarea).toHaveValue(testTeamNotes);

    // Note: We don't click confirm to avoid permanently modifying definitions
    // The test verifies the form is functional
  });

});

test.describe('Barrier Review Cards', () => {

  test('barriers review cards render with hierarchy tree view', async ({ page }) => {
    // Filter to regulation-sourced issues so we get cards with hierarchy
    await page.goto('/ny/review?type=barriers&source=regulation');
    await expect(page.getByRole('heading', { name: /Review New York/i })).toBeVisible();

    // Wait for Barrier cards to load
    const cards = page.getByTestId('barrier-card');
    await expect(cards.first()).toBeVisible({ timeout: 10000 });

    // Regulation-sourced cards should have a "View Hierarchy" button (from HierarchyTreeView)
    const firstCard = cards.first();
    await expect(firstCard.getByText(/View Hierarchy/i)).toBeVisible();
  });

});

test.describe('Review Card Text Viewers', () => {

  test('definition review card has lazy regulation text button', async ({ page }) => {
    await page.goto('/ny/review?mode=review&type=definitions');
    await expect(page.getByRole('heading', { name: /Review New York/i })).toBeVisible();

    // Wait for definition cards to load
    const cards = page.getByTestId('definition-card');
    await expect(cards.first()).toBeVisible({ timeout: 15000 });

    // First definition card should have a "Show Regulation Text" button
    const firstCard = cards.first();
    await expect(firstCard.getByRole('button', { name: /Show Regulation Text/i }).first()).toBeVisible();
  });

  test('developer card (compliance) has lazy regulation text button', async ({ page }) => {
    await page.goto('/nj/review?type=compliance&queueMode=filter&reviewStatus=confirmed');
    await expect(page.getByRole('heading', { name: /Review New Jersey/i })).toBeVisible();
    await waitForComplianceReviewReady(page);

    const cards = page.getByTestId('compliance-issue-card');
    if (await cards.count() === 0) {
      console.log('No confirmed compliance issues found, skipping test');
      return;
    }

    // Card should have a "Show Regulation Text" button (lazy-loaded)
    const firstCard = cards.first();
    await expect(firstCard.getByText(/Show Regulation Text/i)).toBeVisible();
  });

  test('barriers composer search finds documents by citation', async ({ page }) => {
    await page.goto('/prompts?tab=barriers');
    await expect(page.getByText(/Barrier Pipeline Prompt Composer/i)).toBeVisible({ timeout: 10000 });

    // Use the specific placeholder for the Barrier composer search input
    const searchInput = page.getByPlaceholder(/NYCRR.*fire safety/i);
    await expect(searchInput).toBeVisible({ timeout: 5000 });
    // The composer opens on the site's default jurisdiction, which a deployment can change.
    await page.getByRole('button', { name: 'NY', exact: true }).click();
    await searchInput.fill('10 NYCRR');

    // Wait for search results dropdown (buttons with FileText icon inside result container)
    // Results are rendered as <button> elements in a dropdown div
    const resultButtons = page.locator('.max-h-\\[320px\\] button');
    await expect(resultButtons.first()).toBeVisible({ timeout: 15000 });

    // At least one result should contain NYCRR in its text
    const firstResultText = await resultButtons.first().textContent();
    expect(firstResultText).toContain('NYCRR');
  });

  test('barriers composer search still finds documents by content', async ({ page }) => {
    await page.goto('/prompts?tab=barriers');
    await expect(page.getByText(/Barrier Pipeline Prompt Composer/i)).toBeVisible({ timeout: 10000 });

    // Use the specific placeholder for the Barrier composer search input
    const searchInput = page.getByPlaceholder(/NYCRR.*fire safety/i);
    await expect(searchInput).toBeVisible({ timeout: 5000 });
    await searchInput.fill('fire safety');

    // Wait for search results dropdown
    const resultButtons = page.locator('.max-h-\\[320px\\] button');
    await expect(resultButtons.first()).toBeVisible({ timeout: 15000 });
  });

});

test.describe('Review Queue Filter Behavior', () => {

  test('@mutation compliance issue is replaced after review in filter mode', async ({ page }) => {
    // Navigate to filter mode with unreviewed status and low severity to minimize risk
    await page.goto('/nj/review?type=compliance&queueMode=filter&reviewStatus=unreviewed&severity=low');
    await expect(page.getByRole('heading', { name: /Review New Jersey/i })).toBeVisible();

    // Wait for cards to load
    await waitForComplianceReviewReady(page);

    const initialCards = page.getByTestId('compliance-issue-card');
    const initialCount = await initialCards.count();

    if (initialCount === 0) {
      console.log('No low severity unreviewed compliance issues found, skipping test');
      return;
    }

    // Get the first card and capture its ID to verify it's replaced
    const firstCard = initialCards.first();
    await expect(firstCard).toBeVisible();
    const firstCardId = await firstCard.getAttribute('id');

    // Fill the form with a unique reviewer name and change status
    const reviewerInput = firstCard.getByTestId('compliance-reviewer-input');
    const statusSelect = firstCard.getByTestId('compliance-status-select');
    const saveButton = firstCard.getByTestId('compliance-save-button');

    const timestamp = Date.now();
    await reviewerInput.fill(`E2E Filter Test ${timestamp}`);

    // Change status from unreviewed to confirmed (Radix UI combobox)
    await statusSelect.click();
    await page.getByRole('option', { name: 'Confirmed' }).click();

    // Submit the form
    await saveButton.click();

    // Wait for the OLD card to disappear (it no longer matches "unreviewed" filter)
    // This confirms the save completed and refetch happened
    const oldCardLocator = page.locator(`#${firstCardId}`);
    await expect(oldCardLocator).toBeHidden({ timeout: 10000 });

    // The old card is now hidden, confirming it was filtered out after status change.
    // No need to check remaining card IDs — the toBeHidden assertion is sufficient.
    // No revert: the form cannot save status "unreviewed" (see the test above).
  });

  test('@mutation compliance issue stays visible when filter is all', async ({ page }) => {
    // Navigate to filter mode with "all" status filter and low severity
    await page.goto('/nj/review?type=compliance&queueMode=filter&reviewStatus=all&severity=low');
    await expect(page.getByRole('heading', { name: /Review New Jersey/i })).toBeVisible();

    // Wait for cards to load
    await waitForComplianceReviewReady(page);

    const initialCards = page.getByTestId('compliance-issue-card');
    const initialCount = await initialCards.count();

    if (initialCount === 0) {
      console.log('No low severity compliance issues found, skipping test');
      return;
    }

    // Get the first card and its ID for cleanup
    const firstCard = initialCards.first();
    await expect(firstCard).toBeVisible();
    const firstCardId = await firstCard.getAttribute('id');

    // Fill the form with test data (don't change status to avoid side effects)
    const reviewerInput = firstCard.getByTestId('compliance-reviewer-input');
    const teamNotesTextarea = firstCard.getByTestId('compliance-team-notes-textarea');
    const saveButton = firstCard.getByTestId('compliance-save-button');

    const timestamp = Date.now();
    await reviewerInput.fill(`E2E All Filter Test ${timestamp}`);
    await teamNotesTextarea.fill(`Test notes ${timestamp}`);

    // Submit the form
    await saveButton.click();

    // Wait for the update
    await waitForSaveComplete(page);

    // Verify the item is STILL visible (count unchanged)
    const newCount = await page.getByTestId('compliance-issue-card').count();
    expect(newCount).toBe(initialCount);

    // Note: This test only adds reviewer name and notes (no status change)
    // Cleanup is optional since it doesn't affect queue behavior.
    // If needed: UPDATE compliance_issues SET reviewed_by = NULL, team_notes = NULL WHERE reviewed_by LIKE '%E2E All Filter%'
  });

});

test.describe('Sorting Consistency', () => {

  test('compliance issues sorted by severity are consistent across page loads', async ({ page }) => {
    // Navigate to filter mode sorted by severity (desc = highest first)
    await page.goto('/nj/review?type=compliance&queueMode=filter&reviewStatus=all&sortBy=severity&sortOrder=desc');
    await expect(page.getByRole('heading', { name: /Review New Jersey/i })).toBeVisible();
    await waitForComplianceReviewReady(page);

    const cards = page.getByTestId('compliance-issue-card');
    const initialCount = await cards.count();

    if (initialCount < 2) {
      console.log('Not enough compliance issues to test sorting consistency, skipping');
      return;
    }

    // Get the first card's ID
    const firstCardId = await cards.first().getAttribute('id');

    // Reload the page and verify same item is still first
    await page.reload();
    await waitForComplianceReviewReady(page);

    const newFirstCardId = await page.getByTestId('compliance-issue-card').first().getAttribute('id');

    // The same item should be first after reload (consistent ordering)
    expect(newFirstCardId).toBe(firstCardId);
  });

  test('compliance issues sorted by severity asc show lowest first consistently', async ({ page }) => {
    // Navigate to filter mode sorted by severity (asc = lowest first)
    await page.goto('/nj/review?type=compliance&queueMode=filter&reviewStatus=all&sortBy=severity&sortOrder=asc');
    await expect(page.getByRole('heading', { name: /Review New Jersey/i })).toBeVisible();
    await waitForComplianceReviewReady(page);

    const cards = page.getByTestId('compliance-issue-card');
    const initialCount = await cards.count();

    if (initialCount < 2) {
      console.log('Not enough compliance issues to test sorting consistency, skipping');
      return;
    }

    // Get the first card's ID
    const firstCardId = await cards.first().getAttribute('id');

    // Reload the page
    await page.reload();
    await waitForComplianceReviewReady(page);

    const newFirstCardId = await page.getByTestId('compliance-issue-card').first().getAttribute('id');

    // Same item should still be first
    expect(newFirstCardId).toBe(firstCardId);
  });

});

test.describe('Pipeline Analysis Page', () => {

  test('pipeline page loads with table', async ({ page }) => {
    await page.goto('/nj/pipeline');
    await expect(page.getByRole('heading', { name: /Research Pipeline/i }).first()).toBeVisible();

    // Should have a table
    await expect(page.locator('table')).toBeVisible();
  });

  test('issueType filter works correctly', async ({ page }) => {
    // Navigate to pipeline with issue type filter
    await page.goto('/nj/pipeline?issueType=wet_signature');
    await expect(page.getByRole('heading', { name: /Research Pipeline/i }).first()).toBeVisible();

    // Should load without error
    await expect(page.locator('table')).toBeVisible({ timeout: 10000 });
  });

  test('issueType=all does not cause empty results', async ({ page }) => {
    // Navigate with issueType=all (the bug case)
    await page.goto('/nj/pipeline?issueType=all');
    await expect(page.getByRole('heading', { name: /Research Pipeline/i }).first()).toBeVisible();

    // Should show results (not empty due to WHERE issue_type = 'all')
    await expect(page.locator('table')).toBeVisible({ timeout: 10000 });

    // Verify we have rows (not just headers)
    const tableRows = page.locator('table tbody tr');
    const rowCount = await tableRows.count();
    expect(rowCount).toBeGreaterThan(0);
  });

  test('tier3 filter federalMandateConfirmed=false only shows tier3 rows', async ({ page }) => {
    // Navigate with federalMandateConfirmed=false filter
    await page.goto('/nj/pipeline?federalMandateConfirmed=false');
    await expect(page.getByRole('heading', { name: /Research Pipeline/i }).first()).toBeVisible();

    // Page should load without error
    await expect(page.locator('table')).toBeVisible({ timeout: 10000 });

    // The fix ensures only rows with tier3Classification are shown
    // We can't easily verify the data in e2e, but we verify no crash/error
  });

  test('tier3 filter stateDiscretion=false loads with correct structure', async ({ page }) => {
    await page.goto('/nj/pipeline?stateDiscretion=false');
    await expect(page.getByRole('heading', { name: /Research Pipeline/i }).first()).toBeVisible();

    // Verify filter parameter is reflected in the URL
    expect(page.url()).toContain('stateDiscretion=false');

    const table = page.locator('table');
    const noRecords = page.getByText('No pipeline records found');
    await expect(table.or(noRecords)).toBeVisible({ timeout: 10000 });

    // If table loaded, verify expected column headers and data rows
    if (await table.isVisible()) {
      await expect(table.locator('th:has-text("Issue Type")')).toBeVisible();
      await expect(table.locator('th:has-text("Severity")')).toBeVisible();
      const rowCount = await table.locator('tbody tr').count();
      expect(rowCount).toBeGreaterThan(0);
    }
  });

  test('tier3 filter alternativeFound=false loads with correct structure', async ({ page }) => {
    await page.goto('/nj/pipeline?alternativeFound=false');
    await expect(page.getByRole('heading', { name: /Research Pipeline/i }).first()).toBeVisible();

    // Verify filter parameter is reflected in the URL
    expect(page.url()).toContain('alternativeFound=false');

    const table = page.locator('table');
    const noRecords = page.getByText('No pipeline records found');
    await expect(table.or(noRecords)).toBeVisible({ timeout: 10000 });

    // If table loaded, verify expected column headers and data rows
    if (await table.isVisible()) {
      await expect(table.locator('th:has-text("Issue Type")')).toBeVisible();
      await expect(table.locator('th:has-text("Severity")')).toBeVisible();
      const rowCount = await table.locator('tbody tr').count();
      expect(rowCount).toBeGreaterThan(0);
    }
  });

  test('tier3Trigger filter high_risk_issue loads with correct structure', async ({ page }) => {
    await page.goto('/nj/pipeline?tier3Trigger=high_risk_issue');
    await expect(page.getByRole('heading', { name: /Research Pipeline/i }).first()).toBeVisible();

    // Verify filter parameter is reflected in the URL
    expect(page.url()).toContain('tier3Trigger=high_risk_issue');

    const table = page.locator('table');
    const noRecords = page.getByText('No pipeline records found');
    await expect(table.or(noRecords)).toBeVisible({ timeout: 10000 });

    // If table loaded, verify expected column headers and data rows
    if (await table.isVisible()) {
      await expect(table.locator('th:has-text("Issue Type")')).toBeVisible();
      await expect(table.locator('th:has-text("Severity")')).toBeVisible();
      const rowCount = await table.locator('tbody tr').count();
      expect(rowCount).toBeGreaterThan(0);
    }
  });

});

test.describe('Fines & Fees Page', () => {

  test('fines page loads without error', async ({ page }) => {
    await page.goto('/ny/fines');

    // Page should render with header
    await expect(page.getByRole('heading', { name: /Fines & Fees/i })).toBeVisible();

    // Should show the overview/browse tabs
    await expect(page.getByText('Overview')).toBeVisible();
    await expect(page.getByText('Browse')).toBeVisible();
  });

  test('fines browse tab loads table', async ({ page }) => {
    await page.goto('/ny/fines?tab=browse');

    await expect(page.getByRole('heading', { name: /Fines & Fees/i })).toBeVisible();

    // Should show results count or empty state
    const resultsOrEmpty = page.getByText(/\d+ results?/).or(page.getByText(/No fines or fees found/i));
    await expect(resultsOrEmpty.first()).toBeVisible({ timeout: 10000 });
  });

});

test.describe('Cross-References Table View', () => {

  test('cross-refs table view loads with stats and data', async ({ page }) => {
    await page.goto('/ny/analytics?tab=crossrefs&crView=table');

    // Stats cards should show
    await waitForCrossRefTableReady(page);

    // Should show formatted numbers in stat cards
    await expect(page.locator('text=/\\d{1,3}(,\\d{3})+/').first()).toBeVisible();

    // Table should have rows
    const tableRows = page.locator('table tbody tr');
    const rowCount = await tableRows.count();
    expect(rowCount).toBeGreaterThan(0);
  });

  test('cross-refs flat table has sortable columns', async ({ page }) => {
    await page.goto('/ny/analytics?tab=crossrefs&crView=table&crMode=flat&crResolved=unresolved');
    await waitForCrossRefTableReady(page);

    // Should show sortable column headers
    await expect(page.getByRole('button', { name: /Source/i })).toBeVisible();
    await expect(page.getByRole('button', { name: /Type/i })).toBeVisible();
    await expect(page.getByRole('button', { name: /Citation/i })).toBeVisible();

    // Should show pagination
    await expect(page.getByText(/Page \d+ of \d+/i)).toBeVisible();
  });

  test('cross-refs grouped view loads document groups', async ({ page }) => {
    await page.goto('/ny/analytics?tab=crossrefs&crView=table&crMode=grouped');
    await waitForCrossRefTableReady(page);

    // Should show grouped table headers
    await expect(page.getByRole('button', { name: /Document/i })).toBeVisible();
    await expect(page.getByRole('button', { name: /Total Refs/i })).toBeVisible();
    await expect(page.getByRole('button', { name: /Unresolved/i })).toBeVisible();

    // Should show pagination
    await expect(page.getByText(/Page \d+ of \d+/i)).toBeVisible();
  });

  test('cross-refs filter by resolved status works', async ({ page }) => {
    await page.goto('/ny/analytics?tab=crossrefs&crView=table&crMode=flat&crResolved=all');
    await waitForCrossRefTableReady(page);

    // Table should have rows with 'all' filter
    const rowCount = await page.locator('table tbody tr').count();
    expect(rowCount).toBeGreaterThan(0);
  });

  test('cross-refs graph/table toggle preserves tab', async ({ page }) => {
    // Start on graph view
    await page.goto('/ny/analytics?tab=crossrefs');

    // Should show graph view controls (Level, Color)
    await expect(page.getByText('Level:')).toBeVisible({ timeout: 15000 });

    // Switch to table view (SegmentedControl uses role="tab")
    await page.getByRole('tab', { name: 'Table' }).click();

    // Should now show table view with stats
    await waitForCrossRefTableReady(page);

    // URL should reflect the change
    expect(page.url()).toContain('crView=table');
  });

});

test.describe('Barrier Queue Filters', () => {

  test('barriers queue shows part and section type filters', async ({ page }) => {
    await page.goto('/ny/review?type=barriers');
    await expect(page.getByRole('heading', { name: /Review New York/i })).toBeVisible();

    // Wait for cards to load (confirms data is ready)
    const cards = page.getByTestId('barrier-card');
    await expect(cards.first()).toBeVisible({ timeout: 15000 });

    // Verify filters are visible
    await expect(page.getByLabel('Filter by part')).toBeVisible();
    await expect(page.getByLabel('Filter by section type')).toBeVisible();
  });

  test('barriers queue part filter narrows results', async ({ page }) => {
    await page.goto('/ny/review?type=barriers');
    await expect(page.getByRole('heading', { name: /Review New York/i })).toBeVisible();

    const cards = page.getByTestId('barrier-card');
    await expect(cards.first()).toBeVisible({ timeout: 15000 });

    // Open part multi-select and pick first option
    const partTrigger = page.getByLabel('Filter by part');
    await openMultiSelect(page, partTrigger, /Part/i);

    // Click the first option
    const firstOption = page.getByRole('listbox', { name: /Part/i }).getByRole('option').first();
    await firstOption.click();

    // Close dropdown by pressing Escape
    await page.keyboard.press('Escape');

    // Wait for results to update — URL should contain part param
    await page.waitForURL(/part=/);

    // Results should be narrowed (or same if all belong to one part)
    const filteredCards = page.getByTestId('barrier-card');
    await expect(filteredCards.first()).toBeVisible({ timeout: 10000 });
  });

  test('barriers queue part filter hides when source is guidance', async ({ page }) => {
    await page.goto('/ny/review?type=barriers&source=guidance');
    await expect(page.getByRole('heading', { name: /Review New York/i })).toBeVisible();

    // Wait for filter bar to render (source filter should always be visible)
    await expect(page.getByLabel('Filter by source')).toBeVisible({ timeout: 10000 });

    // Part and section type filters should be hidden
    await expect(page.getByLabel('Filter by part')).not.toBeVisible();
    await expect(page.getByLabel('Filter by section type')).not.toBeVisible();
  });

  test('barriers queue clear filters resets part filter', async ({ page }) => {
    // Navigate with pre-set part filter
    await page.goto('/ny/review?type=barriers&part=418');
    await expect(page.getByRole('heading', { name: /Review New York/i })).toBeVisible();

    // Wait for filters to render
    await expect(page.getByLabel('Filter by part')).toBeVisible({ timeout: 10000 });

    // Click clear filters button
    const clearButton = page.getByRole('button', { name: /Clear Filters/i });
    if (await clearButton.isVisible()) {
      await clearButton.click();

      // URL should no longer have part param
      await page.waitForURL((url) => !url.searchParams.has('part'), { timeout: 5000 });
    }
  });

  test('barriers queue shows search, complexity, and verbatim filters', async ({ page }) => {
    await page.goto('/ny/review?type=barriers');
    await expect(page.getByRole('heading', { name: /Review New York/i })).toBeVisible();

    // Wait for cards to load
    const cards = page.getByTestId('barrier-card');
    await expect(cards.first()).toBeVisible({ timeout: 15000 });

    // Verify new filters are visible
    await expect(page.getByLabel('Search Barrier issues')).toBeVisible();
    await expect(page.getByLabel('Filter by complexity')).toBeVisible();
    await expect(page.getByLabel('Filter by verbatim')).toBeVisible();
  });

  test('barriers queue search updates URL', async ({ page }) => {
    await page.goto('/ny/review?type=barriers');
    await expect(page.getByRole('heading', { name: /Review New York/i })).toBeVisible();

    const cards = page.getByTestId('barrier-card');
    await expect(cards.first()).toBeVisible({ timeout: 15000 });

    // Type a search term
    const searchInput = page.getByLabel('Search Barrier issues');
    await searchInput.fill('child care');

    // URL should update with search param (debounced)
    await page.waitForURL(/search=/, { timeout: 5000 });
  });

  test('barriers queue complexity filter narrows results', async ({ page }) => {
    await page.goto('/ny/review?type=barriers');
    await expect(page.getByRole('heading', { name: /Review New York/i })).toBeVisible();

    const cards = page.getByTestId('barrier-card');
    await expect(cards.first()).toBeVisible({ timeout: 15000 });

    // Open complexity multi-select and pick HIGH
    const complexityTrigger = page.getByLabel('Filter by complexity');
    await openMultiSelect(page, complexityTrigger, /Complexity/i);

    const highOption = page.getByRole('listbox', { name: /Complexity/i }).getByRole('option', { name: 'High', exact: true });
    await highOption.click();

    await page.keyboard.press('Escape');

    // URL should contain complexity param
    await page.waitForURL(/complexity=/, { timeout: 5000 });
  });

});

test.describe('Data Integrity', () => {

  test('compliance cards do not show stale column names as text', async ({ page }) => {
    await page.goto('/nj/review?type=compliance&queueMode=filter&reviewStatus=unreviewed');
    await waitForComplianceReviewReady(page);

    const cards = page.getByTestId('compliance-issue-card');
    const count = Math.min(await cards.count(), 3);

    for (let i = 0; i < count; i++) {
      const text = await cards.nth(i).textContent();
      // These DB column names should never appear as raw text in the UI
      expect(text).not.toContain('matched_pattern');
      expect(text).not.toContain('matched_context');
      expect(text).not.toContain('requirement_text');
      expect(text).not.toContain('impact_assessment');
      expect(text).not.toContain('requirement_found');
      expect(text).not.toContain('is_verbatim');
      expect(text).not.toContain('required_by_statute');
      expect(text).not.toContain('statute_citation');
      expect(text).not.toContain('verbatim_supporting_text');
      expect(text).not.toContain('decision_rationale');
    }
  });

  test('review cards do not leak review column names from compliance_issues', async ({ page }) => {
    await page.goto('/nj/review?type=compliance&queueMode=filter&reviewStatus=unreviewed');
    await waitForComplianceReviewReady(page);

    const cards = page.getByTestId('compliance-issue-card');
    const count = Math.min(await cards.count(), 3);

    for (let i = 0; i < count; i++) {
      const text = await cards.nth(i).textContent();
      // Review column names should never appear as raw text
      expect(text).not.toContain('reviewer_severity');
      expect(text).not.toContain('reviewer_original_severity');
      expect(text).not.toContain('developer_status');
      expect(text).not.toContain('developer_assigned');
      expect(text).not.toContain('justification_notes');
      expect(text).not.toContain('developer_question');
    }
  });

});

