"""Sustainability and impact reporting frameworks.

Includes: SASB, GRI, TCFD/IFRS S2, SFDR PAI, EDCI, UNPRI, Theory of Change,
and cross-reference mappings between all frameworks.
"""

from impact_vision.impact.frameworks.sasb import SASBStandard, get_sasb_industries, match_sasb_industry
from impact_vision.impact.frameworks.gri import GRIStandard, get_gri_standards, match_gri_topics
from impact_vision.impact.frameworks.tcfd import TCFDFramework, assess_tcfd_alignment, get_tcfd_framework
from impact_vision.impact.frameworks.sfdr_pai import SFDRIndicator, get_pai_indicators, assess_sfdr_compliance
from impact_vision.impact.frameworks.edci import (
    EDCICompletenessReport,
    EDCICompletenessRow,
    EDCIMetric,
    assess_edci_completeness,
    assess_edci_coverage,
    get_edci_metrics,
    portfolio_edci_completeness,
)
from impact_vision.impact.frameworks.unpri import UNPRIPrinciple, get_unpri_principles, assess_unpri_alignment
from impact_vision.impact.frameworks.theory_of_change import (
    TheoryOfChange, ToCPrinciple, get_rs_group_principles, get_giin_toc_checklist,
    assess_toc_alignment, assess_toc_completeness,
)
from impact_vision.impact.frameworks.cross_reference import (
    CrossReference, lookup_by_iris, lookup_by_gri, lookup_by_edci, lookup_by_sfdr,
    lookup_by_issb, lookup_by_esrs,
    search_cross_references, get_all_cross_references, format_cross_reference,
)
from impact_vision.impact.frameworks.pcaf import (
    FinancedEmissionsInput, FinancedEmissionsResult, PCAFRollup,
    calculate_financed_emissions, rollup_pcaf,
)
from impact_vision.impact.frameworks.sbti import (
    SBTiClaim, SBTiAlignmentCheck, check_sbti_alignment,
    SBTiFINZInput, SBTiFINZResult, assess_sbti_finz,
)
from impact_vision.impact.frameworks.eu_taxonomy import (
    EconomicActivity, TaxonomyAlignmentResult, assess_taxonomy_alignment,
)
from impact_vision.impact.frameworks.tnfd import (
    TNFDDisclosure, TNFDInput, TNFDAssessmentResult, TNFD_DISCLOSURES, assess_tnfd, assess_nature_disclosures,
)
from impact_vision.impact.frameworks.cdp import (
    CDPResponse, CDPIntakeResult, parse_cdp_responses,
)
from impact_vision.impact.frameworks.vsme import (
    VSMEDisclosure, VSMEDisclosureResult, VSMEAssessmentResult,
    VSME_DISCLOSURES, get_vsme_disclosures, assess_vsme,
)
from impact_vision.impact.frameworks.two_x import (
    TwoXInput, TwoXDimensionResult, TwoXResult,
    assess_2x_criteria, screen_2x_from_text,
)
from impact_vision.impact.frameworks.tisfd import (
    TISFDDisclosure, TISFDAssessmentResult, TISFD_DISCLOSURES,
    get_tisfd_disclosures, assess_tisfd_readiness,
)
from impact_vision.impact.frameworks.iso_53001 import (
    assess_iso_53001_readiness, list_iso_53001_clauses,
)
from impact_vision.impact.frameworks.b_corp_v2 import (
    assess_b_corp_v2, list_b_corp_v2_topics,
)
from impact_vision.impact.frameworks.impact_frontiers_norms import (
    assess_iprn_alignment, list_iprn_requirements,
)
from impact_vision.impact.frameworks.hkfrs_s2 import hkfrs_s2_gap
from impact_vision.impact.frameworks.hk_pack import assess_hk_pack
from impact_vision.impact.frameworks.uk_sdr_impact import (
    assess_uk_sdr_impact, list_uk_sdr_impact_criteria,
)
from impact_vision.impact.frameworks.asean_taxonomy import (
    assess_asean_taxonomy, list_asean_taxonomy_activities,
)
from impact_vision.impact.frameworks.icma_impact import (
    assess_icma_impact, list_icma_criteria,
)
from impact_vision.impact.frameworks.giin_compass import (
    CompassIndicatorInput, CompassIndicatorResult,
    assess_giin_compass, compute_compass_indicator, list_giin_compass_dimensions,
)

__all__ = [
    "SASBStandard", "get_sasb_industries", "match_sasb_industry",
    "GRIStandard", "get_gri_standards", "match_gri_topics",
    "TCFDFramework", "assess_tcfd_alignment", "get_tcfd_framework",
    "SFDRIndicator", "get_pai_indicators", "assess_sfdr_compliance",
    "EDCICompletenessReport", "EDCICompletenessRow", "EDCIMetric",
    "assess_edci_completeness", "get_edci_metrics", "assess_edci_coverage",
    "portfolio_edci_completeness",
    "UNPRIPrinciple", "get_unpri_principles", "assess_unpri_alignment",
    "TheoryOfChange", "ToCPrinciple", "get_rs_group_principles",
    "get_giin_toc_checklist", "assess_toc_alignment", "assess_toc_completeness",
    "CrossReference", "lookup_by_iris", "lookup_by_gri", "lookup_by_edci",
    "lookup_by_sfdr", "lookup_by_issb", "lookup_by_esrs", "search_cross_references",
    "get_all_cross_references", "format_cross_reference",
    # Phase 13 frameworks
    "FinancedEmissionsInput", "FinancedEmissionsResult", "PCAFRollup",
    "calculate_financed_emissions", "rollup_pcaf",
    "SBTiClaim", "SBTiAlignmentCheck", "check_sbti_alignment",
    "SBTiFINZInput", "SBTiFINZResult", "assess_sbti_finz",
    "EconomicActivity", "TaxonomyAlignmentResult", "assess_taxonomy_alignment",
    "TNFDDisclosure", "TNFDInput", "TNFDAssessmentResult", "TNFD_DISCLOSURES", "assess_tnfd",
    "CDPResponse", "CDPIntakeResult", "parse_cdp_responses",
    "VSMEDisclosure", "VSMEDisclosureResult", "VSMEAssessmentResult",
    "VSME_DISCLOSURES", "get_vsme_disclosures", "assess_vsme",
    "TwoXInput", "TwoXDimensionResult", "TwoXResult",
    "assess_2x_criteria", "screen_2x_from_text",
    "TISFDDisclosure", "TISFDAssessmentResult", "TISFD_DISCLOSURES",
    "get_tisfd_disclosures", "assess_tisfd_readiness",
    # v0.21 2025-2026 standards
    "assess_iso_53001_readiness", "list_iso_53001_clauses",
    "assess_b_corp_v2", "list_b_corp_v2_topics",
    "assess_iprn_alignment", "list_iprn_requirements",
    "hkfrs_s2_gap", "assess_hk_pack",
    "assess_uk_sdr_impact", "list_uk_sdr_impact_criteria",
    "assess_asean_taxonomy", "list_asean_taxonomy_activities",
    "assess_icma_impact", "list_icma_criteria",
    "assess_nature_disclosures",
    "CompassIndicatorInput", "CompassIndicatorResult",
    "assess_giin_compass", "compute_compass_indicator", "list_giin_compass_dimensions",
]
