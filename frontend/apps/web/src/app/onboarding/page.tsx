import { PageHeader } from '@/components/layout/PageHeader';
import { OnboardingGuide } from '@/components/onboarding/OnboardingGuide';

export default function OnboardingPage() {
  return (
    <div className="bg-[var(--color-background)]">
      <PageHeader
        title="Volunteer Onboarding"
        description="Welcome to the Deproceduralizer! Work through these 7 steps to get familiar with the tool and start reviewing AI-identified regulatory burden."
      />
      <OnboardingGuide />
    </div>
  );
}
