import { PageHeader } from '@/components/layout/PageHeader';
import { OnboardingGuide } from '@/components/onboarding/OnboardingGuide';
import { getAllStateStats } from '@/lib/actions/dashboard';
import { VALID_JURISDICTIONS } from '@/types/state';

export default async function OnboardingPage() {
  const statsResult = await getAllStateStats();
  // Jurisdictions the compliance research pipeline has not been run for: their compliance steps are left out
  const withoutCompliance = statsResult.success
    ? VALID_JURISDICTIONS.filter((code) => (statsResult.data[code]?.complianceIssues?.total ?? 0) === 0)
    : [];

  return (
    <div className="bg-[var(--color-background)]">
      <PageHeader
        title="Volunteer Onboarding"
        description="Welcome to the Deproceduralizer! Work through these steps to get familiar with the tool and start reviewing AI-identified regulatory burden."
      />
      <OnboardingGuide withoutCompliance={withoutCompliance} />
    </div>
  );
}
