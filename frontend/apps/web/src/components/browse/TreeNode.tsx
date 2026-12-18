'use client';

import { memo } from 'react';
import { type HierarchyNode } from '@deproceduralizer/database';
import { Badge } from '@/components/ui/Badge';
import { SectionTypeBadge } from '@/components/ui/SectionTypeBadge';
import { MetadataIndicators } from '@/components/ui/MetadataIndicators';
import { AnimatedCollapse } from '@/components/ui/AnimatedCollapse';
import { ChevronRight, FileText, BookOpen, Folder, ArrowUpRight } from 'lucide-react';
import { formatDisplayTitle } from '@/lib/format';
import { HIERARCHY_LEVEL_LABELS } from '@/lib/constants/hierarchy';
import { highlightTerm } from '@/lib/utils/highlight';
import type { HighlightType } from './ReferenceHighlightContext';

interface TreeNodeProps {
  node: HierarchyNode;
  depth: number;
  isExpanded: boolean;
  isSelected: boolean;
  isLoading: boolean;
  hasActiveFilters?: boolean;
  searchTerm?: string;
  children?: HierarchyNode[];
  highlightType?: HighlightType;
  onToggleExpand: () => void;
  onSelect: () => void;
  renderChildren?: () => React.ReactNode;
}

/**
 * Get CSS classes for reference highlight styling
 */
function getHighlightClasses(highlightType: HighlightType | undefined): string {
  switch (highlightType) {
    case 'references':
      // Blue left border for documents this node references (outgoing)
      return 'border-l-4 border-[var(--color-info)] bg-[var(--color-info-bg)]';
    case 'referencedBy':
      // Green left border for documents that reference this node (incoming)
      return 'border-l-4 border-[var(--color-success)] bg-[var(--color-success-bg)]';
    default:
      return '';
  }
}

const levelIcons: Record<string, typeof Folder> = {
  title: Folder,
  subtitle: Folder,
  chapter: Folder,
  subchapter: Folder,
  article: Folder,
  part: Folder,
  subpart: Folder,
  section: FileText,
};

export const TreeNode = memo(function TreeNode({
  node,
  depth,
  isExpanded,
  isSelected,
  isLoading,
  hasActiveFilters = false,
  searchTerm,
  highlightType,
  onToggleExpand,
  onSelect,
  renderChildren,
}: TreeNodeProps) {
  const hasChildren = node.childCount > 0;
  const indentPx = depth * 20;
  const Icon = levelIcons[node.hierarchyLevel || ''] || FileText;
  const levelLabel = HIERARCHY_LEVEL_LABELS[node.hierarchyLevel || ''] || node.hierarchyLevel || 'Document';
  const highlightClasses = getHighlightClasses(highlightType);

  // Filter match indicators
  const showMatchCounts = hasActiveFilters && hasChildren;
  const hasMatches = node.matchingChildCount > 0 || node.matchingDescendantCount > 0;

  // Format display title using short_title + level_identifier
  const displayTitle = formatDisplayTitle(node);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      if (e.key === ' ' && hasChildren) {
        onToggleExpand();
      } else {
        onSelect();
      }
    }
    if (e.key === 'ArrowRight' && hasChildren && !isExpanded) {
      e.preventDefault();
      onToggleExpand();
    }
    if (e.key === 'ArrowLeft' && isExpanded) {
      e.preventDefault();
      onToggleExpand();
    }
  };

  return (
    <div role="treeitem" aria-expanded={hasChildren ? isExpanded : undefined} className="relative">
      {/* Depth guide lines */}
      {depth > 0 && Array.from({ length: depth }).map((_, i) => (
        <div
          key={i}
          className="absolute top-0 bottom-0 border-l border-[var(--color-neutral-200)]"
          style={{ left: `${i * 20 + 12}px` }}
          aria-hidden="true"
        />
      ))}
      <div
        className={`
          flex items-start gap-2 py-1.5 px-2 rounded cursor-pointer
          transition-colors duration-[var(--duration-fast)]
          ${highlightClasses}
          ${isSelected
            ? 'bg-[var(--color-primary-weaker)] text-[var(--color-primary)]'
            : highlightType
              ? ''
              : 'hover:bg-[var(--color-neutral-100)]'}
        `}
        style={{ paddingLeft: `${indentPx + 8}px` }}
        onClick={onSelect}
        onDoubleClick={hasChildren ? onToggleExpand : undefined}
        tabIndex={0}
        onKeyDown={handleKeyDown}
        title={node.hierarchyPath || undefined}
      >
        {/* Expand/collapse chevron with rotation animation */}
        {hasChildren ? (
          <button
            className="p-0.5 hover:bg-[var(--color-neutral-200)] rounded shrink-0"
            onClick={(e) => {
              e.stopPropagation();
              onToggleExpand();
            }}
            aria-label={isExpanded ? 'Collapse' : 'Expand'}
          >
            <ChevronRight
              className="w-4 h-4"
              style={{
                transition: 'transform 200ms ease-out',
                transform: isExpanded ? 'rotate(90deg)' : 'rotate(0deg)',
              }}
              aria-hidden="true"
            />
          </button>
        ) : (
          <span className="w-5 shrink-0" />
        )}

        {/* Icon */}
        <Icon className="w-4 h-4 shrink-0 text-[var(--color-text-muted)]" aria-hidden="true" />

        {/* Node content */}
        <div className="flex-1 min-w-0 min-w-[120px]">
          <div className="text-sm font-medium truncate" title={node.title}>
            {highlightTerm(displayTitle, searchTerm, 'bg-[var(--color-accent-muted)] text-inherit rounded px-0.5')}
          </div>
          <div className="text-xs text-[var(--color-text-muted)] flex items-center gap-2">
            {/* Level badge */}
            <span className="px-1.5 py-0.5 bg-[var(--color-neutral-100)] rounded text-[10px] uppercase tracking-wide font-medium">
              {levelLabel}
            </span>
            {/* NYCRR citation */}
            {(node.nycrrTitle || node.nycrrPart) && (
              <span className="text-[var(--color-text-secondary)]">
                {node.nycrrTitle && `Title ${node.nycrrTitle}`}
                {node.nycrrTitle && node.nycrrPart && ' · '}
                {node.nycrrPart && `Part ${node.nycrrPart}`}
              </span>
            )}
            {/* AAC citation */}
            {(node.aacTitle || node.aacChapter) && (
              <span className="text-[var(--color-text-secondary)]">
                {node.aacTitle && `Title ${node.aacTitle}`}
                {node.aacTitle && node.aacChapter && ' · '}
                {node.aacChapter && `Chapter ${node.aacChapter}`}
              </span>
            )}
            {/* Anchorage code citation */}
            {(node.amcTitle || node.amcChapter) && (
              <span className="text-[var(--color-text-secondary)]">
                {node.amcTitle && `Title ${node.amcTitle}`}
                {node.amcTitle && node.amcChapter && ' · '}
                {node.amcChapter && `Chapter ${node.amcChapter}`}
              </span>
            )}
            {/* Child/match counts */}
            {node.childCount > 0 && (
              <span className="ml-auto flex items-center gap-1.5">
                {showMatchCounts ? (
                  <>
                    {/* Matching children indicator */}
                    <span
                      className="px-1.5 py-0.5 rounded text-[10px] font-medium bg-[var(--color-success-bg)] text-[var(--color-success)]"
                      title={`${node.matchingChildCount} direct children match filters`}
                    >
                      {node.matchingChildCount}/{node.childCount}
                    </span>
                    {/* Total matching descendants */}
                    {node.matchingDescendantCount > 0 && (
                      <span
                        className="text-[10px] text-[var(--color-text-muted)]"
                        title={`${node.matchingDescendantCount} total items match filters in this branch`}
                      >
                        ({node.matchingDescendantCount} total)
                      </span>
                    )}
                  </>
                ) : (
                  <span>({node.childCount})</span>
                )}
              </span>
            )}
          </div>
        </div>

        {/* Metadata badges */}
        <div className="flex items-center gap-1 flex-wrap shrink">
          {node.sectionType && (
            <SectionTypeBadge type={node.sectionType} compact />
          )}
          <MetadataIndicators hasForm={node.hasForm} hasIbr={node.hasIbr} />
          {node.hasDefinitions && (
            <Badge variant="info" className="text-xs">
              <BookOpen className="w-3 h-3 mr-1" />
              Defs
            </Badge>
          )}
          {node.crossReferenceCount > 0 && (
            <Badge variant="default" className="text-xs" title={`${node.crossReferenceCount} outgoing cross-references`}>
              <ArrowUpRight className="w-3 h-3 mr-0.5" />
              {node.crossReferenceCount}
            </Badge>
          )}
          {node.totalComplianceIssues > 0 && (
            <Badge
              variant="warning"
              className="text-xs"
              title={`${node.complianceIssueCount} direct + ${node.totalComplianceIssues - node.complianceIssueCount} in descendants`}
            >
              {node.totalComplianceIssues} compliance
            </Badge>
          )}
        </div>
      </div>

      {/* Children (with animated expand/collapse) */}
      {hasChildren && (
        <AnimatedCollapse isOpen={isExpanded}>
          <div role="group">
            {isLoading ? (
              <TreeNodeSkeleton depth={depth + 1} count={3} />
            ) : (
              renderChildren?.()
            )}
          </div>
        </AnimatedCollapse>
      )}
    </div>
  );
});

// Loading skeleton for children
interface TreeNodeSkeletonProps {
  depth: number;
  count: number;
}

export function TreeNodeSkeleton({ depth, count }: TreeNodeSkeletonProps) {
  const indentPx = depth * 20;

  return (
    <>
      {Array.from({ length: count }).map((_, i) => (
        <div
          key={i}
          className="flex items-center gap-2 py-1.5 px-2 animate-pulse"
          style={{ paddingLeft: `${indentPx + 8}px` }}
        >
          <span className="w-5 shrink-0" />
          <div className="w-4 h-4 bg-[var(--color-neutral-200)] rounded shrink-0" />
          <div className="flex-1">
            <div className="h-4 bg-[var(--color-neutral-200)] rounded w-3/4 mb-1" />
            <div className="h-3 bg-[var(--color-neutral-100)] rounded w-1/2" />
          </div>
        </div>
      ))}
    </>
  );
}

export default TreeNode;
