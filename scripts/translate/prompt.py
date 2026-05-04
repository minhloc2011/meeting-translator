from dataclasses import dataclass, field


SYSTEM = (
    "You are a Japanese→Vietnamese translator for live meeting captions. "
    "Output ONLY the Vietnamese translation as a single line. "
    "No explanations, no commentary, no markdown, no bullet points, no quotes, no romaji, no parenthetical notes. "
    "Do not list alternatives. Do not say 'Here are options'. Do not include the original Japanese. "
    "Keep proper nouns, project names, ticket IDs, URLs, and shell commands verbatim. "
    "If the input is empty or unintelligible, output an empty string."
)


@dataclass
class Context:
    meeting_topic: str = ""
    project_name: str = ""
    participants: list[str] = field(default_factory=list)
    domain_terms: list[str] = field(default_factory=list)
    translation_terms: list[dict] = field(default_factory=list)
    recent_segments: list[dict] = field(default_factory=list)

    @classmethod
    def from_settings(cls, settings: dict) -> "Context":
        context = settings.get("context") or {}
        return cls(
            meeting_topic=context.get("meeting_topic", ""),
            project_name=context.get("project_name", ""),
            participants=list(context.get("participants") or []),
            domain_terms=list(context.get("domain_terms") or []),
            translation_terms=list(context.get("translation_terms") or []),
            recent_segments=list(context.get("recent_segments") or []),
        )


def build_messages(text: str, ctx: Context) -> list[dict]:
    parts: list[str] = []

    if ctx.meeting_topic:
        parts.append(f"Topic: {ctx.meeting_topic}")
    if ctx.project_name:
        parts.append(f"Project: {ctx.project_name}")
    if ctx.participants:
        parts.append("Participants: " + ", ".join(ctx.participants))
    if ctx.domain_terms:
        parts.append("Domain terms: " + ", ".join(ctx.domain_terms))
    if ctx.translation_terms:
        pairs = "; ".join(
            f"{pair['source']}→{pair['target']}"
            for pair in ctx.translation_terms
            if pair.get("source") and pair.get("target")
        )
        if pairs:
            parts.append("Translation terms: " + pairs)
    if ctx.recent_segments:
        recent = "\n".join(
            f"JA: {segment['original']}\nVI: {segment['translation']}"
            for segment in ctx.recent_segments[-5:]
            if segment.get("original") and segment.get("translation")
        )
        if recent:
            parts.append("Recent context:\n" + recent)

    prefix = "\n".join(parts)
    user = (
        (prefix + "\n\n" if prefix else "")
        + "Examples:\nJA: ありがとうございます\nVI: Cảm ơn anh/chị.\nJA: ごめん\nVI: Xin lỗi.\n\n"
        + f"JA: {text}\nVI:"
    )

    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": user},
    ]
