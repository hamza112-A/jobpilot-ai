"""Synonym/abbreviation groups for SKILLS_VOCABULARY (Phase 7 Part A).

A job posting and a candidate's profile rarely use the exact same
spelling for the same skill ("JS" vs "JavaScript", "Postgres" vs
"PostgreSQL", "React.js" vs "React"). Without this, the rule-based
matcher would score a perfectly qualified candidate as "missing" a
skill purely because of spelling, which is misleading, not accurate.

This is deliberately NOT "treat everything as equivalent" - each group
is a tight set of alternate spellings/abbreviations for literally the
same technology, never different-but-related technologies (e.g. React
and Vue are never grouped together, even though both are frontend
frameworks).

Each canonical skill not listed here has no known synonym and matches
only its own literal spelling, exactly as before this module existed.
"""

SKILL_SYNONYMS: dict[str, list[str]] = {
    "javascript": ["js"],
    "typescript": ["ts"],
    "postgresql": ["postgres"],
    "react": ["react.js", "reactjs"],
    "node.js": ["node", "nodejs"],
    "next.js": ["nextjs"],
    "vue": ["vue.js", "vuejs"],
    "angular": ["angular.js", "angularjs"],
    "kubernetes": ["k8s"],
    "ci/cd": ["cicd", "continuous integration", "continuous deployment"],
    "machine learning": ["ml"],
    "artificial intelligence": ["ai"],
    "python": ["py"],
    "c#": ["csharp", "c sharp"],
    "c++": ["cpp"],
    ".net": ["dotnet", "dot net"],
    "mongodb": ["mongo"],
    "github actions": ["gh actions"],
}


def all_surface_forms(canonical_skill: str) -> list[str]:
    """The canonical spelling plus every known synonym for it."""
    return [canonical_skill, *SKILL_SYNONYMS.get(canonical_skill, [])]
