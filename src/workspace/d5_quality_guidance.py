"""Versioned draft and repair instructions for sealed D5 continuations.

Examples are invented instructional fixtures, not provider observations or labels.
"""

GUIDANCE_VERSION = "d5-quality-guidance-v20.1"
TARGETED_GUIDANCE_VERSION = "d5-quality-guidance-v20.2"
GUIDANCE_VERSIONS = (GUIDANCE_VERSION, TARGETED_GUIDANCE_VERSION)
CHECKER_GUIDANCE_VERSION = "d5-checker-coverage-routing-v20.3"

CHECKER_COVERAGE = (
    "For every comparison part, decide whether the selected passages support the requested "
    "comparison, a narrower comparative finding, or neither. A contrast in what the excerpts "
    "report can be meaningful without common benchmarks. It does not establish a difference "
    "in performance. When the answer abstains, distinguish unavailable evidence from an omitted "
    "supported narrower contrast. Record that distinction in coverage_checks[part_id].decision "
    "and explain the specific limitation or missed contrast in its reason and critiques. Use "
    "uncertain for the part when its coverage cannot be decided. This includes uncertainty about "
    "whether a narrower contrast would actually answer the request; do not route it to prose."
)

CHECKER_PROSE = (
    "Review actual factual premises and assertions in model-authored prose outside the scored "
    "claims. A neutral question can use cited claim links for context without asserting a premise. "
    "A factual premise must refer to a cited, scored claim and add no new assertion. Use "
    "prose_findings for unsupported factual assertions and prose_uncertainties when an actual "
    "premise or assertion cannot be judged. A server-rendered comparison abstention such as "
    "'I cannot establish the requested comparison from the selected evidence' is an answer "
    "disposition. Whether that disposition leaves a supported narrower contrast unanswered "
    "belongs to the relevant part's coverage judgment. Do not invent certainty about either "
    "coverage or factual prose. Genuine uncertainty in either judgment blocks progression."
)

_COMMON = """Write one independently testable finding per claim. Split independently true or false benchmark numbers and comparator outcomes. Repeat each finding's study scope, comparator, metric and conditions, or explicitly say which are not reported; do not infer missing definitions. Keep a coherent causal or procedural relationship together when it expresses one finding; do not fragment steps merely to satisfy a checker. Cite evidence for the whole claim and check every reference against the current response. Preserve qualifications and requested-part priority. Explain available abstract-level content usefully and identify specific missing methods without inventing them.

Qualitative method comparisons can be supported without a shared benchmark. Performance comparisons require compatible tasks, metrics, comparators and conditions. For comparison-only evidence gaps, retain separately cited source notes where policy permits; do not turn a performance gap into blanket abstention. Context references cannot establish an answer to a comparison. Mark answered only with actual answer claim IDs and no gaps; partial needs answer IDs and genuine remaining gaps. Required missing application context requires full abstention with no claims or claim references. Check all prose, coverage, atomicity, support, qualifications and priority under the existing contract; never weaken abstention rules."""

_REPAIR = """Use the one permitted repair only where the governing policy allows it, then recheck the complete current response. Address the checker's specific findings without fabricating evidence, suppressing genuine gaps, or treating instructions as proof of compliance. No additional repair or recheck is authorized by this guidance."""


_COMPARE = """For a requested comparison, make one explicit, independently testable contrast in a single claim, using selected handles from both sources in that claim. Both passages must support the same comparative finding. Synthetic example only: “In the selected excerpts, Method A alternates reasoning with environment actions, whereas Method B uses reflection tokens to decide when to retrieve.” Cite A's mechanism passage and B's mechanism passage on this one claim, and put its claim ID in the comparison part's answer_claim_ids. Do not copy this example or its fictional methods into your answer.

Two separate source claims are context, even if one comes from each paper. If the passages cannot support a shared comparative finding, set the comparison part to lacks_evidence, use its genuine gap_reasons, leave answer_claim_ids empty and put the useful source notes in context_claim_ids. A separately requested source-note part can still use those notes as answers. Use partial only when there is an actual supported comparison plus a remaining gap. An explicit qualitative contrast does not establish relative performance on incompatible benchmarks."""

_LEARN = """Carry the source's exact strength of assertion into each claim. For example, “perhaps an expected trade-off” may be rendered as “the authors suggest this may be an expected trade-off”. Do not rewrite it as an observed or established trade-off. Preserve could, may, perhaps, and any scope or conditions that limit the finding.

Split findings that could independently be true or false. An observed derailment, difficulty recovering, the authors' tentative interpretation, and a proposed motivation must not be bundled into one claim. Retain the relevant qualifiers and selected citations in each resulting claim. Keep a coherent step-by-step mechanism together when its steps describe a single claim."""

_TARGETED_REPAIR = {
    "learn": "In repair, re-read each selected passage, restore the tentative qualifiers, and split the independently testable findings into separate cited claims. If the evidence cannot support the original wording, narrow the claim or leave a gap. Update every affected answer and context reference to the emitted claims.",
    "research": "In repair, recheck every comparison answer claim as a whole against one selected passage from each source. Replace parallel source notes with a genuinely supported comparative finding, or move them to context and explicitly abstain on the comparison. Keep all genuine remaining gaps and answer only from the selected passages.",
}


def guidance(
    purpose: str, *, revision: str = GUIDANCE_VERSION, mode: str | None = None
) -> str:
    """Return immutable authoring instructions for the selected draft or repair version."""
    if purpose not in ("draft", "repair"):
        raise ValueError("purpose must be draft or repair")
    text = _COMMON if purpose == "draft" else _COMMON + "\n\n" + _REPAIR
    if revision == GUIDANCE_VERSION:
        return text
    if revision != TARGETED_GUIDANCE_VERSION or mode not in _TARGETED_REPAIR:
        raise ValueError("unknown authoring guidance revision or mode")
    text += "\n\n" + (_LEARN if mode == "learn" else _COMPARE)
    if purpose == "repair":
        text += "\n\n" + _TARGETED_REPAIR[mode]
    return text


# Labels and excerpts are deliberately synthetic; these are not gold judgments.
SYNTHETIC_EXAMPLES = (
    {
        "label": "separate_comparators",
        "source": "In Task A, method M improved accuracy by 8 percentage points over baseline B and by 5 percentage points over baseline C on the held-out set.",
        "claims": (
            {
                "text": "On Task A's held-out set, M scored 8 percentage points higher accuracy than B.",
                "handles": ["u1"],
                "required_scope": "abstract",
            },
            {
                "text": "On Task A's held-out set, M scored 5 percentage points higher accuracy than C.",
                "handles": ["u1"],
                "required_scope": "abstract",
            },
        ),
    },
    {
        "label": "coherent_process",
        "source": "The method reads a document and uses the returned text to select a response.",
        "claims": (
            {
                "text": "The method reads a document and uses the returned text to select a response.",
                "handles": ["u2"],
                "required_scope": "abstract",
            },
        ),
    },
)
