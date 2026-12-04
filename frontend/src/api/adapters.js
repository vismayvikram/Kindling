/**
 * Adapters for transforming live API payloads into clean component prop shapes.
 * Preserves deterministic numbers directly from the database and OpenAlex.
 */

export function adaptSearchResult(item) {
  if (!item) return null;
  return {
    doi: item.doi,
    openalex_id: item.openalex_id,
    title: item.title || 'Untitled',
    authors: item.authors || [],
    author_count: item.author_count || (item.authors ? item.authors.length : 0),
    year: item.year,
    cited_by: item.cited_by_count ?? 0,
    is_oa: Boolean(item.is_oa),
    pdf_url: item.pdf_url,
    in_cohort: Boolean(item.in_cohort),
    badge: item.badge || 'Unchecked',
    vitality: item.vitality != null ? Math.round(item.vitality) : null,
    repo_name: item.repo_name,
    confidence: item.link_confidence != null ? item.link_confidence : 0,
    gap: item.gap != null ? Math.round(item.gap) : null,
  };
}

export function adaptPaperDetails(data) {
  if (!data) return null;
  const work = data.work || {};
  const link = data.link || {};
  const scores = data.scores || {};
  const impact = data.impact || {};
  const rawInputs = scores.raw_inputs || {};

  const isLinked = Boolean(link.is_linked && link.repo);
  const badge = scores.badge || (isLinked ? 'Dormant' : 'Unlinked');

  return {
    status: data.status || 'ready',
    doi: data.doi || work.doi,
    title: work.title || 'Untitled',
    authors: work.authors || [],
    year: work.year,
    abstract: work.abstract || '',
    cited_by: work.cited_by_count ?? 0,
    field: work.field || '',
    oa_url: work.oa_url,
    repo_name: link.repo || null,
    license: rawInputs.H?.has_license ? 'Open Source License' : (scores.license || null),
    badge: badge,
    vitality: scores.V != null ? Math.round(scores.V) : 0,
    R: scores.R != null ? Math.round(scores.R) : 0,
    S: scores.S != null ? Math.round(scores.S) : 0,
    B: scores.B != null ? Math.round(scores.B) : 0,
    H: scores.H != null ? Math.round(scores.H) : 0,
    bus_factor: scores.bus_factor ?? 0,
    impact: impact.I != null ? Math.round(impact.I) : 0,
    gap: impact.gap != null ? Math.round(impact.gap) : 0,
    difficulty: impact.difficulty || 'medium',
    confidence: link.confidence != null ? link.confidence : 0,
    tier: link.tier || 'citation_file',
    tier_label: link.confidence_tier_label || 'citation file',
    evidence: link.evidence || {},
    raw_inputs: rawInputs,
    explanations: scores.explanations || {},
    digest: data.digest || null,
    depend_count: data.depend_count ?? 0,
    voted: Boolean(data.voted)
  };
}

export function adaptOrphan(item, rankIndex = 1) {
  if (!item) return null;
  return {
    rank: rankIndex,
    work_id: item.work_id,
    doi: item.doi,
    title: item.title,
    year: item.year,
    cited_by_count: item.cited_by_count ?? 0,
    field: item.field || 'General',
    repo_name: item.repo_name,
    license: item.license || 'None',
    license_flag: item.license_flag || null,
    badge: item.badge || 'Dormant',
    vitality: item.vitality != null ? Math.round(item.vitality) : 0,
    impact: item.impact != null ? Math.round(item.impact) : 0,
    gap: item.gap != null ? Math.round(item.gap) : 0,
    difficulty: item.difficulty || 'medium',
    confidence: item.link_confidence ?? 0.65,
    tier: 'citation_file',
    researchers_depend: item.depend_count ?? 0,
    raw_inputs: item.raw_inputs || {}
  };
}

export function adaptRepoDetails(data) {
  if (!data) return null;
  const scores = data.scores || {};
  const rawInputs = scores.raw_inputs || {};

  return {
    repo_name: data.full_name,
    default_branch: data.default_branch || 'main',
    license: data.license || 'None',
    archived: Boolean(data.archived),
    language_bytes: data.language_bytes || 0,
    last_commit_at: data.last_commit_at,
    badge: scores.badge || 'Dormant',
    vitality: scores.V != null ? Math.round(scores.V) : 0,
    R: scores.R != null ? Math.round(scores.R) : 0,
    S: scores.S != null ? Math.round(scores.S) : 0,
    B: scores.B != null ? Math.round(scores.B) : 0,
    H: scores.H != null ? Math.round(scores.H) : 0,
    bus_factor: scores.bus_factor ?? 0,
    raw_inputs: rawInputs,
    explanations: scores.explanations || {},
    linked_works: (data.linked_papers || []).map((p) => ({
      work_id: p.work_id,
      doi: p.doi,
      title: p.title,
      year: p.year,
      cited_by: p.cited_by_count ?? 0,
      confidence: p.confidence ?? 1.0,
      tier: p.tier || 'citation_file',
      impact: p.impact != null ? Math.round(p.impact) : 0,
      gap: p.gap != null ? Math.round(p.gap) : 0,
      difficulty: p.difficulty || 'medium'
    })),
    digest: data.digest || null,
    brief: data.brief || null,
    depend_count: data.depend_count ?? 0
  };
}

export function adaptBrief(data, repoFullName) {
  if (!data) return null;
  return {
    repo_name: repoFullName,
    model: data.model || 'llm',
    generated_at: data.generated_at,
    available: data.available !== false,
    cached: Boolean(data.cached),
    what_it_does: data.what_it_does || 'No summary available.',
    current_condition: data.current_condition || 'Repository health metrics evaluated.',
    step_zero: data.step_zero || 'Audit repository license and attribution terms before making changes.',
    top_problems: (data.top_problems || []).map((p) => ({
      summary: typeof p === 'string' ? p : p.summary,
      issue_number: p.issue_number || null,
      issue_url: p.issue_url || null
    })),
    first_tasks: (data.first_tasks || []).map((t) => ({
      title: t.title || 'Task',
      why: t.why || '',
      area: t.area || 'Maintenance',
      difficulty: t.difficulty || 'medium',
      issue_number: t.issue_number || null,
      issue_url: t.issue_url || null
    })),
    first_week_plan: Array.isArray(data.first_week_plan) ? data.first_week_plan : []
  };
}

export function adaptInstitutionAudit(data) {
  if (!data) return null;
  const dist = data.badge_distribution || { Healthy: 0, Fragile: 0, Dormant: 0, Unlinked: 0 };
  const total = data.works_in_db || (dist.Healthy + dist.Fragile + dist.Dormant + dist.Unlinked) || 1;

  return {
    id: data.openalex_institution_id,
    name: data.openalex_institution_id,
    total_works: data.total_works_from_api ?? data.works_fetched,
    works_scored: data.works_in_db ?? 0,
    capped_at: data.capped_at,
    link_coverage_pct: data.link_coverage_pct ?? 0,
    badge_distribution: dist,
    at_risk: (data.most_at_risk || []).map((item, idx) => ({
      rank: idx + 1,
      doi: item.doi,
      title: item.title,
      repo_name: item.repo_name,
      badge: item.badge || 'Dormant',
      vitality: item.vitality != null ? Math.round(item.vitality) : 0,
      impact: item.impact != null ? Math.round(item.impact) : 0,
      gap: item.gap != null ? Math.round(item.gap) : 0,
      confidence: item.link_confidence ?? 0.65
    }))
  };
}

