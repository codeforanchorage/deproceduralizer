'use client';

import Link from 'next/link';
import { Container } from '@/components/layout/Container';
import { useSavedJurisdiction } from '@/hooks';
import { JURISDICTION_CONFIG, VALID_JURISDICTIONS, type JurisdictionCode } from '@/types/state';
import {
  BarChart3,
  FlaskConical,
  FolderTree,
  Code,
  ClipboardCheck,
  BookOpen,
  Lightbulb,
  CheckSquare,
  type LucideIcon,
} from 'lucide-react';

/** A checklist line; `compliance` marks one that needs compliance-issue results. */
type ChecklistItem = string | { text: string; compliance: true };

interface OnboardingStep {
  title: string;
  icon: LucideIcon;
  /** Path inside the jurisdiction ('' is its home page), or an absolute path when `global`. */
  path: string;
  global?: boolean;
  /** Text after the link, e.g. which tab to open. */
  routeNote?: string;
  description: string;
  checklist: ChecklistItem[];
  goal: string;
  /** The whole step needs compliance-issue results. */
  compliance?: boolean;
}

const STEPS: OnboardingStep[] = [
  {
    title: 'Get Oriented — Analytics Dashboard',
    icon: BarChart3,
    path: '/analytics',
    description: 'Start here to get the big picture before diving into details.',
    checklist: [
      'Browse the section type distribution — see how regulations are categorized',
      { text: 'Review compliance issue counts by type and severity — there are 49 issue types we scan for', compliance: true },
      { text: 'Check the pipeline tier progression — shows how many issues have been through each stage of AI analysis', compliance: true },
      'Look at Barrier severity distribution — this is the 18-category barrier framework analysis',
    ],
    goal: 'Understand the scale of what we\'re analyzing and how we categorize regulatory burden.',
  },
  {
    title: 'Explore the Pipeline View',
    icon: FlaskConical,
    path: '/pipeline',
    compliance: true,
    description: 'This shows the research pipeline — the multi-stage AI analysis process.',
    checklist: [
      'Review the tier progression (Tier 1 filtering → Tier 2 classification → Tier 3 web search verification)',
      'Look at the classification breakdown — burdensome vs. justified vs. neutral',
      'Browse the priority picks — these are issues flagged as most burdensome',
      'Click into 1-2 specific issues to see the full analysis detail (document context, AI reasoning, statute citations)',
    ],
    goal: 'Understand how raw regex matches become validated compliance findings through the AI pipeline.',
  },
  {
    title: 'Browse Regulatory Documents',
    icon: FolderTree,
    path: '',
    description: 'Explore how regulations are structured and navigate the corpus.',
    checklist: [
      'Try the table view — filter by severity or issue types to see how regulations are tagged',
      'Try the browse view — navigate the hierarchy (Title → Chapter → Part → Section)',
      'Click into 2-3 individual regulations to see their detail pages — note summaries, definitions, and linked compliance issues',
      'Check out the Glossary (under Explorer) — see how defined terms are extracted and linked',
      'Glance at Guidance Documents (under Explorer) — sub-regulatory documents that interpret the regulations, where they have been loaded',
    ],
    goal: 'Get comfortable navigating the regulatory corpus and understand how documents relate to each other.',
  },
  {
    title: 'Understand the Prompts',
    icon: Code,
    path: '/prompts',
    global: true,
    description: 'This is where all the AI prompts that power the analysis are defined.',
    checklist: [
      'Browse the Core prompts — these handle definitions and foundational analysis',
      'Browse the Compliance Issue prompts (49) — each one targets a specific type of regulatory burden',
      'Browse the Barrier prompts (18) — these are the barrier framework categories for implementation analysis',
      'Read through 2-3 prompts in detail to understand what the AI is being asked to look for',
      'Note the feedback counts — you can provide feedback on any prompt if you think it could be improved',
    ],
    goal: 'Understand what the AI is looking for and how it\'s instructed. If something seems wrong in the results, it often traces back to the prompt.',
  },
  {
    title: 'Review Barrier Results',
    icon: ClipboardCheck,
    path: '/review',
    routeNote: 'Barrier tab',
    description: 'The Barrier analysis uses a single enriched pass to categorize regulatory burden across 18 categories.',
    checklist: [
      'Browse through several Barrier results to see how regulations are categorized',
      'Pay attention to the severity ratings and category assignments',
      'Note whether the AI\'s reasoning makes sense for the regulatory text shown',
    ],
    goal: 'See how the AI categorizes regulatory burden and start forming opinions about accuracy.',
  },
  {
    title: 'Review Compliance Issues (Main Review Work)',
    icon: CheckSquare,
    path: '/review',
    routeNote: 'Compliance Issues tab',
    compliance: true,
    description: 'This is where the core review work happens. You\'ll be validating AI findings.',
    checklist: [
      'Start in Suggestion Mode (default) — the AI groups related issues for efficient review',
      'Review 3-5 compliance issues: read the flagged text, the AI analysis, and check if the classification is correct',
      'Look at statute citations — does the statute actually mandate the requirement?',
      'Try Filter Mode (queueMode=filter) to browse issues by type, severity, or tier status',
      'Try filtering by different issue types to see the variety of problems found',
    ],
    goal: 'Get hands-on with the review process. This is the primary work volunteers will be doing — validating whether the AI correctly identified regulatory burden.',
  },
  {
    title: 'Explore Other Review Tabs',
    icon: ClipboardCheck,
    path: '/review',
    routeNote: 'other tabs',
    description: 'Explore the full scope of review work available.',
    checklist: [
      'Check the Definitions tab — review extracted regulatory definitions',
      'Check the Needs More Info tab — issues that need additional research or clarification',
    ],
    goal: 'Understand the full scope of review work available.',
  },
];

const TIPS = [
  { text: 'Trust your judgment — if the AI\'s classification doesn\'t match your reading of the regulation, that\'s valuable feedback' },
  { text: 'Context matters — click through to the full regulation to understand the broader context around a flagged section' },
  { text: 'We want feedback — if something in the app is confusing or could be better, tell the team. We\'re actively improving the tool' },
  { text: 'Coverage differs by jurisdiction — some have no guidance documents or standards loaded, and not every title has been analyzed' },
];

const QUICK_REFERENCE: { section: string; path: string; global?: boolean; description: string }[] = [
  { section: 'Analytics', path: '/analytics', description: 'High-level stats and charts' },
  { section: 'Pipeline', path: '/pipeline', description: 'AI analysis progression and priority issues' },
  { section: 'Table View', path: '', description: 'Filterable list of all regulations' },
  { section: 'Browse', path: '/browse', description: 'Hierarchical navigation' },
  { section: 'Glossary', path: '/definitions', description: 'Extracted defined terms' },
  { section: 'Guidance', path: '/guidance', description: 'Sub-regulatory guidance documents' },
  { section: 'Prompts', path: '/prompts', global: true, description: 'All AI prompts with feedback' },
  { section: 'Review', path: '/review', description: 'Review queues (compliance, barriers, definitions)' },
];

interface OnboardingGuideProps {
  /** Jurisdictions with no compliance-issue results; their compliance steps are left out. */
  withoutCompliance: JurisdictionCode[];
}

export function OnboardingGuide({ withoutCompliance }: OnboardingGuideProps) {
  const [jurisdiction, setJurisdiction] = useSavedJurisdiction();
  const hasCompliance = !withoutCompliance.includes(jurisdiction);
  const steps = STEPS.filter((step) => hasCompliance || !step.compliance);
  const jurisdictionNames = VALID_JURISDICTIONS.map((code) => JURISDICTION_CONFIG[code].name).join(', ');
  const hrefFor = (item: { path: string; global?: boolean }) =>
    item.global ? item.path : `/${jurisdiction}${item.path}`;

  return (
      <Container size="2xl" className="py-6 space-y-8">
        {/* Intro */}
        <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-6">
          <div className="flex items-start gap-3">
            <BookOpen className="h-5 w-5 mt-0.5 text-[var(--color-primary)]" />
            <div>
              <p className="text-sm text-[var(--color-text-secondary)]">
                This tool uses AI to scan administrative codes ({jurisdictionNames}) for procedural
                barriers, outdated requirements, and unnecessary complexity. The findings are
                machine-generated; your work reviewing and validating them is critical.
              </p>
              <div className="flex flex-wrap items-center gap-2 mt-3">
                <span className="text-sm text-[var(--color-text-secondary)]">The links below open:</span>
                {VALID_JURISDICTIONS.map((code) => (
                  <button
                    key={code}
                    type="button"
                    onClick={() => setJurisdiction(code)}
                    aria-pressed={code === jurisdiction}
                    className={`rounded-md border px-2.5 py-1 text-sm font-medium transition-colors ${
                      code === jurisdiction
                        ? 'border-[var(--color-primary)] bg-[var(--color-primary)] text-white'
                        : 'border-[var(--color-border)] text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-raised)]'
                    }`}
                  >
                    {JURISDICTION_CONFIG[code].name}
                  </button>
                ))}
              </div>
              {!hasCompliance && (
                <p className="text-sm text-[var(--color-text-secondary)] mt-3">
                  The compliance research pipeline has not been run for {JURISDICTION_CONFIG[jurisdiction].name} yet,
                  so the steps about compliance issues are left out. Its findings are in the barrier analysis.
                </p>
              )}
            </div>
          </div>
        </div>

        {/* Steps */}
        <div className="space-y-6">
          {steps.map((step, index) => {
            const Icon = step.icon;
            const checklist = step.checklist
              .filter((item) => hasCompliance || typeof item === 'string')
              .map((item) => (typeof item === 'string' ? item : item.text));
            return (
              <div
                key={step.title}
                className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] overflow-hidden"
              >
                {/* Step header */}
                <div className="flex items-center gap-3 px-6 py-4 border-b border-[var(--color-border)] bg-[var(--color-surface-raised)]">
                  <span className="flex items-center justify-center h-7 w-7 rounded-full bg-[var(--color-primary)] text-white text-sm font-semibold">
                    {index + 1}
                  </span>
                  <Icon className="h-5 w-5 text-[var(--color-text-secondary)]" />
                  <h2 className="text-base font-semibold text-[var(--color-text)]">
                    {step.title}
                  </h2>
                </div>

                <div className="px-6 py-4 space-y-4">
                  {/* Route link */}
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-medium text-[var(--color-text-tertiary)] uppercase tracking-wide">Go to:</span>
                    <Link
                      href={hrefFor(step)}
                      className="text-sm font-medium text-[var(--color-primary)] hover:underline"
                    >
                      {hrefFor(step)}
                    </Link>
                    {step.routeNote && (
                      <span className="text-sm text-[var(--color-text-secondary)]">→ {step.routeNote}</span>
                    )}
                  </div>

                  <p className="text-sm text-[var(--color-text-secondary)]">
                    {step.description}
                  </p>

                  {/* Checklist */}
                  <ul className="space-y-2">
                    {checklist.map((item, i) => (
                      <li key={i} className="flex items-start gap-2 text-sm text-[var(--color-text)]">
                        <span className="mt-1 h-4 w-4 rounded border border-[var(--color-border)] flex-shrink-0" />
                        {item}
                      </li>
                    ))}
                  </ul>

                  {/* Goal callout */}
                  <div className="rounded-md bg-[var(--color-primary-faint)] border border-[var(--color-border)] px-4 py-3">
                    <p className="text-sm text-[var(--color-text)]">
                      <span className="font-semibold">Goal:</span> {step.goal}
                    </p>
                  </div>
                </div>
              </div>
            );
          })}
        </div>

        {/* Tips */}
        <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-6">
          <div className="flex items-center gap-2 mb-4">
            <Lightbulb className="h-5 w-5 text-[var(--color-warning)]" />
            <h2 className="text-base font-semibold text-[var(--color-text)]">Tips for Reviewers</h2>
          </div>
          <ul className="space-y-3">
            {TIPS.map((tip, i) => (
              <li key={i} className="flex items-start gap-2 text-sm text-[var(--color-text-secondary)]">
                <span className="text-[var(--color-text-tertiary)]">&bull;</span>
                {tip.text}
              </li>
            ))}
          </ul>
        </div>

        {/* Quick Reference */}
        <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] overflow-hidden">
          <div className="px-6 py-4 border-b border-[var(--color-border)] bg-[var(--color-surface-raised)]">
            <h2 className="text-base font-semibold text-[var(--color-text)]">Quick Reference</h2>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-[var(--color-border)]">
                  <th className="px-6 py-3 text-left font-medium text-[var(--color-text-secondary)]">Section</th>
                  <th className="px-6 py-3 text-left font-medium text-[var(--color-text-secondary)]">URL</th>
                  <th className="px-6 py-3 text-left font-medium text-[var(--color-text-secondary)]">What You&apos;ll Find</th>
                </tr>
              </thead>
              <tbody>
                {QUICK_REFERENCE.map((ref) => (
                  <tr key={ref.section} className="border-b border-[var(--color-border)] last:border-b-0">
                    <td className="px-6 py-3 font-medium text-[var(--color-text)]">{ref.section}</td>
                    <td className="px-6 py-3">
                      <Link
                        href={hrefFor(ref)}
                        className="text-[var(--color-primary)] hover:underline"
                      >
                        {hrefFor(ref)}
                      </Link>
                    </td>
                    <td className="px-6 py-3 text-[var(--color-text-secondary)]">{ref.description}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </Container>
  );
}
