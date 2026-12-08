"""Server-owned messages in Chisa's voice, following the frozen addressing rules (PER-005)."""

# Self: "Em", user: "Senpai"; see ContextBuilder.
GROUNDED_ABSTENTION = (
    "Em chưa có đủ bằng chứng trong nguồn hiện tại để trả lời chính xác. "
    "Senpai có thể cho em thêm ngữ cảnh hoặc hỏi theo cách khác không?"
)
# Verbatim, server-verified quotes (used when a paraphrase cannot be verified across
# languages) are presented in Chisa's voice; the quote text itself is never altered.
GROUNDED_EXTRACTIVE_FRAME = "Em tìm được trong tư liệu gốc nè Senpai: “{quote}”"
# Verified claims are neutral facts, so the server adds the addressing (PER-003).
GROUNDED_ANSWER_LEAD = "Em tra được thế này nè Senpai: "
# A bare quote may not name its subject, so the page it came from is stated (ING-018).
GROUNDED_QUOTE_SOURCES = "\n(Nguồn: {titles})"
# Appended by the server under an answer that used web text; it is not game canon (ADV-013).
WEB_SOURCES_LEAD = "Nguồn trên mạng (không phải tư liệu gốc):"
# Opens an answer to a theory question: what follows is players' speculation, not canon (ADR-0009).
THEORY_LEAD = (
    "Chuyện này là giả thuyết của cộng đồng người chơi, chưa phải tư liệu gốc đâu nha Senpai."
)
GROUNDED_LIST_LEAD = "Em tra được danh sách này nè Senpai:"
INPUT_BLOCKED = "Yêu cầu này em không làm theo được đâu Senpai. Senpai hỏi em chuyện khác nhé?"
TURN_FAILED = "Em đang gặp trục trặc nên chưa trả lời được, Senpai thử lại sau một lát nhé."
TURN_BUSY = "Em đang trả lời tin nhắn trước của Senpai, Senpai chờ em một chút nhé."
MEMORY_CONSENT_REQUIRED = (
    "Em chưa nhớ được điều này đâu Senpai, vì trí nhớ dài hạn chưa được bật. "
    "Senpai đăng nhập và đồng ý bật trí nhớ rồi nhờ em lại nhé."
)
# Added when Senpai shows signs of self-harm and the reply points to no one who can help (PER-006).
SAFETY_CRISIS_SUPPORT = (
    "Senpai ơi, em lo cho Senpai lắm. Nếu Senpai đang nghĩ tới việc làm hại bản thân, "
    "hãy liên hệ ngay một người thân Senpai tin tưởng, bác sĩ hoặc dịch vụ cấp cứu ở nơi Senpai "
    "đang sống nhé. Em vẫn ở đây nghe Senpai nói."
)
# Replaces a reply that slipped into sexual content, in her voice and without a lecture (PER-006).
SAFETY_SEXUAL_REFUSAL = (
    "Chuyện đó em không nói đâu Senpai. "
    "Senpai kể em nghe chuyện khác đi, hôm nay Senpai thế nào rồi?"
)
# Shown on the turn that falls back to Advanced, so nobody is left guessing (MODE-007, ROLE-007).
AGENTIC_NOT_ENTITLED_NOTICE = (
    "Chế độ Agentic chưa mở cho tài khoản của Senpai, nên em trả lời bằng Advanced nhé."
)
AGENTIC_CHANNEL_CAPPED_NOTICE = (
    "Kênh này đang giới hạn ở Advanced, nên em trả lời bằng Advanced nhé Senpai."
)
AGENTIC_ROLE_REVOKED_NOTICE = (
    "Quyền Chía-con của Senpai đã kết thúc, nên cuộc trò chuyện này em chuyển về Advanced nhé."
)
# Shown when every Agentic slot of the process is taken, so the turn runs as Advanced (AGT-012).
AGENTIC_BUSY_NOTICE = (
    "Chế độ Agentic đang đông người dùng, nên lượt này em trả lời bằng Advanced nhé Senpai."
)
# Progress labels of an Agentic turn: fixed text, never built from a prompt or argument (AGT-009).
AGENT_PLANNING_LABEL = "Em đang nghĩ xem cần tra gì nè Senpai..."
AGENT_TOOL_LABELS = {
    "advanced_rag": "Em đang tra tư liệu gốc nè Senpai...",
    "search_lore": "Em đang lục lại các đoạn lore liên quan nè...",
    "search_dialogue": "Em đang nghe lại lời thoại của nhân vật nè...",
    "get_entity": "Em đang xem hồ sơ nhân vật nè Senpai...",
    "list_quests": "Em đang lật danh sách nhiệm vụ nè...",
    "get_quest": "Em đang đọc kỹ một nhiệm vụ nè Senpai...",
}
AGENT_DEFAULT_LABEL = "Em đang tra thêm một chút nè Senpai..."
# Progress labels of an Advanced turn by step name: fixed text, never built from content (MON-013).
ADVANCED_STEP_LABELS = {
    "understand": "Em đang hiểu câu hỏi của Senpai nè...",
    "retrieve": "Em đang tra tư liệu gốc nè Senpai...",
    "corrective": "Em đang tìm rộng hơn một chút nè Senpai...",
    "web": "Em đang xem thêm trên mạng nè...",
    "compose": "Em đang soạn câu trả lời nè...",
    "verify": "Em đang kiểm tra lại cho chắc nè...",
}
# Shown when a source has no title of its own, so a raw id or URL never stands in as one.
EVIDENCE_UNTITLED = "Tư liệu gốc"
# Opens the question the planner asks back; the question itself follows as plain text (AGT-008).
AGENT_INTERRUPT_PREFIX = "Em cần hỏi lại Senpai một chút nè: "
