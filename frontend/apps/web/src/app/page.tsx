import { Container } from '@/components/layout';
import { StateCard, HomeHero, RegulatoryLandscape } from '@/components/home';
import { getDashboardStats, getAllStateStats } from '@/lib/actions/dashboard';
import { getGuidanceOverviewStats } from '@/lib/actions/guidance-documents';
import { getBarrierBurdenStats, getBarrierStatusCounts, getBarrierCategories } from '@/lib/actions/barrier';
import { getFinesOverviewStats } from '@/lib/actions/fines';
import { DEFAULT_JURISDICTION, VALID_JURISDICTIONS, type JurisdictionCode } from '@/types/state';
import { Alert } from '@/components/ui';

/**
 * Home page dashboard with aggregate stats, regulatory landscape, and jurisdiction cards.
 */
export default async function HomePage() {
  const [aggregateResult, stateStatsResult, barrierCategoriesResult, jurisdictionStats] = await Promise.all([
    getDashboardStats(),
    getAllStateStats(),
    getBarrierCategories(DEFAULT_JURISDICTION),
    Promise.all(
      VALID_JURISDICTIONS.map(async (jurisdiction) => {
        const [guidance, burden, fines, barrier] = await Promise.all([
          getGuidanceOverviewStats(jurisdiction),
          getBarrierBurdenStats(jurisdiction),
          getFinesOverviewStats(jurisdiction),
          getBarrierStatusCounts(jurisdiction),
        ]);
        return {
          jurisdiction,
          guidance: guidance.success ? guidance.data : null,
          burden: burden.success ? burden.data : null,
          fines: fines.success ? fines.data : null,
          barrier: barrier.success ? barrier.data : null,
        };
      })
    ),
  ]);

  // Handle errors
  if (!aggregateResult.success) {
    return (
      <>
        <div className="bg-[var(--color-primary-faint)] border-b border-[var(--color-neutral-200)]">
          <Container size="2xl" className="py-8">
            <p className="text-xs tracking-[0.15em] font-medium uppercase text-[var(--color-primary-mid)]">
              Regulatory Analysis Dashboard
            </p>
          </Container>
        </div>
        <Container size="2xl" className="py-6">
          <Alert variant="error">
            Failed to load dashboard stats: {aggregateResult.error}
          </Alert>
        </Container>
      </>
    );
  }

  if (!stateStatsResult.success) {
    return (
      <>
        <div className="bg-[var(--color-primary-faint)] border-b border-[var(--color-neutral-200)]">
          <Container size="2xl" className="py-8">
            <p className="text-xs tracking-[0.15em] font-medium uppercase text-[var(--color-primary-mid)]">
              Regulatory Analysis Dashboard
            </p>
          </Container>
        </div>
        <Container size="2xl" className="py-6">
          <Alert variant="error">
            Failed to load state stats: {stateStatsResult.error}
          </Alert>
        </Container>
      </>
    );
  }

  const aggregateStats = aggregateResult.data;
  const stateStats = stateStatsResult.data;

  // Each landscape card opens the site's default jurisdiction when it has that
  // kind of data, and otherwise the first jurisdiction that does, so a card never
  // shows one jurisdiction's count above a link to another's empty page.
  const statsFor = (code: JurisdictionCode) => jurisdictionStats.find((s) => s.jurisdiction === code);
  const jurisdictionWith = (count: (code: JurisdictionCode) => number | undefined): JurisdictionCode =>
    [DEFAULT_JURISDICTION, ...VALID_JURISDICTIONS].find((code) => (count(code) ?? 0) > 0) ?? DEFAULT_JURISDICTION;

  // Totals across every jurisdiction
  const aggregateGuidanceTotal = jurisdictionStats.reduce((sum, s) => sum + (s.guidance?.total ?? 0), 0);
  const aggregateGuidanceAgencies = jurisdictionStats.reduce((sum, s) => sum + (s.guidance?.byAgency?.length ?? 0), 0);
  const aggregateFinesTotal = jurisdictionStats.reduce((sum, s) => sum + (s.fines?.total ?? 0), 0);
  const aggregateFinesAgencies = jurisdictionStats.reduce((sum, s) => sum + (s.fines?.uniqueAgencies ?? 0), 0);
  const aggregateBarrierTotal = jurisdictionStats.reduce((sum, s) => sum + (s.barrier?.total ?? 0), 0);
  const aggregateBarrierUnreviewed = jurisdictionStats.reduce((sum, s) => sum + (s.barrier?.unreviewed ?? 0), 0);
  const barrierTopCategory = barrierCategoriesResult.success
    ? barrierCategoriesResult.data
        .filter((c) => c.category.toLowerCase() !== 'other')
        .sort((a, b) => b.count - a.count)[0]?.category ?? null
    : null;

  return (
    <>
      <HomeHero
        stats={aggregateStats}
        stateStats={stateStats}
        guidanceTotal={aggregateGuidanceTotal}
        barrierTotal={aggregateBarrierTotal}
        barrierUnreviewed={aggregateBarrierUnreviewed}
      />

      <Container size="2xl" className="py-6 space-y-8">
        {/* Regulatory Landscape */}
        <section>
          <h2 className="text-lg font-semibold text-[var(--color-text)] mb-4">
            Regulatory Landscape
          </h2>
          <RegulatoryLandscape
            complianceStats={aggregateStats.complianceIssues}
            guidanceStats={{ total: aggregateGuidanceTotal, agencyCount: aggregateGuidanceAgencies }}
            finesStats={{ total: aggregateFinesTotal, uniqueAgencies: aggregateFinesAgencies }}
            barrierStats={{ total: aggregateBarrierTotal, unreviewed: aggregateBarrierUnreviewed, topCategory: barrierTopCategory }}
            jurisdictions={{
              compliance: jurisdictionWith((code) => stateStats[code]?.complianceIssues?.total),
              barrier: jurisdictionWith((code) => statsFor(code)?.barrier?.total),
              guidance: jurisdictionWith((code) => statsFor(code)?.guidance?.total),
              fines: jurisdictionWith((code) => statsFor(code)?.fines?.total),
            }}
          />
        </section>

        {/* Jurisdictions */}
        <section>
          <h2 className="text-lg font-semibold text-[var(--color-text)] mb-4">
            Jurisdictions
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
            {jurisdictionStats.map(({ jurisdiction, guidance, burden, barrier }) => (
              <StateCard
                key={jurisdiction}
                jurisdiction={jurisdiction}
                stats={stateStats[jurisdiction]}
                guidanceTotal={guidance?.total}
                burdenStats={burden}
                barrierStats={barrier}
              />
            ))}
          </div>
        </section>
      </Container>
    </>
  );
}
