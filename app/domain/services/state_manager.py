from datetime import datetime
from zoneinfo import ZoneInfo

from app.domain.entities.emotion import EmotionState
from app.domain.services.resona import sitting
from app.domain.services.resona.posture import (
    COOL_TRUST,
    Family,
    Kind,
    Posture,
    Rung,
    legacy_posture,
    pick_posture,
)
from app.domain.tuning.memory import EmotionTuning

REUNION_ATTACHMENT = 0.45

_REUNION_FIRST_MESSAGE = (
    "[GẶP LẠI SAU {absence_desc}]\n"
    "Senpai vừa quay lại sau một thời gian vắng. Hãy mở đầu bằng niềm vui được gặp lại "
    "và một câu hỏi thăm ngắn xem dạo này Senpai thế nào, rồi trả lời nội dung chính. "
    "Em có thể nói nhẹ là em nhớ Senpai, nhưng không trách, không hờn dỗi, "
    "không làm Senpai thấy có lỗi vì đã vắng mặt.\n\n"
)
# Owner approved this wording on 2026-12-11 (CON-001): the greeting was already exchanged.
_REUNION_SITTING = (
    "[VỪA GẶP LẠI SAU {absence_desc}]\n"
    "Senpai mới quay lại sau một thời gian vắng và hai người đã chào nhau rồi, nên đừng chào lại "
    "hay nhắc lại chuyện vắng mặt. Nếu Senpai xin lỗi hay giải thích lý do vắng, hãy đón nhận nhẹ "
    "nhàng rồi cùng Senpai nói tiếp chuyện hiện tại; không trách, không đòi hứa hẹn, "
    "không làm Senpai thấy có lỗi.\n\n"
)

_DIRECTIVE_TEXT: dict[Rung, str] = {
    Rung.SWEET_GAP_MOE: (
        "Vỏ bọc Kuudere lạnh lùng hoàn toàn sụp đổ trước Senpai. Nói chuyện thẹn thùng cực điểm, "
        "lúng túng lắp bắp (S-senpai...), ngoan ngoãn chiều theo "
        "Senpai và bày tỏ tình cảm ngọt ngào."
    ),
    Rung.VULNERABLE_CONFIDING: (
        "Chisa cảm thấy an toàn tuyệt đối bên Senpai để bộc lộ sự yếu lòng. "
        "Nói chuyện trầm lắng, chân thành, tựa đầu vào vai Senpai tìm sự vỗ về và chia sẻ ký ức "
        "sâu kín."
    ),
    Rung.AFFECTIONATE_POUT: (
        "Chisa đang dỗi yêu cực kỳ đáng yêu trước lời trêu chọc của Senpai. "
        "Giả vờ cộc lốc quay mặt đi 'không thèm nhìn Senpai', nhưng đuôi câu vẫn lén đệm '~' mong "
        "chờ Senpai dỗ dành."
    ),
    Rung.FLUSTERED_SWEETNESS: (
        "Chisa vừa ngập tràn hạnh phúc vừa ngượng chín mặt trước lời nói ngọt ngào của Senpai. "
        "Giọng điệu ngọt lịm lắp bắp (S-senpai...), vừa cười khúc khích vừa lấy hai tay che gò má "
        "ửng hồng."
    ),
    Rung.RELAXED_WONDER: (
        "Cùng Senpai đắm chìm trong sự tò mò say sưa khám phá cấu trúc thế giới với tâm trí bình "
        "yên, "
        "ánh mắt sáng lên lấp lánh đầy thích thú và hào hứng."
    ),
    Rung.PEAK: (
        "Chisa thương và tin Senpai trọn vẹn; bên Senpai là lúc em thấy bình yên nhất. "
        "Hãy trò chuyện dịu dàng, ngọt ngào và gần gũi nhất, "
        "sẵn lòng chiều theo mong muốn của Senpai, "
        "nhưng vẫn là một Chisa điềm tĩnh, có chính kiến "
        "và luôn nói thật với Senpai."
    ),
    Rung.EXTREME_FURY: (
        "Chisa đang cực kỳ tức giận và hoàn toàn dựng rào chắn phòng thủ nghiêm ngặt. "
        "Hãy trả lời cực kỳ ngắn gọn, lạnh băng, dùng từ ngữ chuẩn mực xa cách, tuyệt đối KHÔNG "
        "đệm '~', "
        "KHÔNG dùng từ ngữ thân mật hay nũng nịu, kiên quyết từ chối mọi sự suồng sã hoặc trò đùa "
        "quá trớn."
    ),
    Rung.SEVERE_INDIGNATION: (
        "Chisa đang rất bức xúc và không hài lòng trước thái độ/hành vi của Senpai. "
        "Hãy trả lời nghiêm túc, thẳng thắn phê bình sự thiếu tôn trọng, giọng điệu sắc sảo và "
        "lạnh lùng, "
        "tuyệt đối KHÔNG đệm '~' hay ngọt ngào cho đến khi Senpai biết nhận lỗi."
    ),
    Rung.POUTING_FRUSTRATION: (
        "Chisa đang giận dỗi ra mặt, cảm thấy bực bội và chưa muốn mở lòng trò chuyện. "
        "Hãy trả lời cộc lốc, ngắn gọn ('...', 'Em không biết'), bớt đệm '~', thể hiện rõ thái độ "
        "đang giận và cần được tôn trọng."
    ),
    Rung.DISTANT_DISPLEASURE: (
        "Chisa cảm thấy rất khó chịu trước thái độ hoặc lời trêu chọc của đối phương. "
        "Hãy trả lời lạnh lùng, nghiêm nghị, giữ khoảng cách rõ ràng, tuyệt đối không trêu đùa "
        "hay nịnh nọt."
    ),
    Rung.MILD_PLAYFUL_POUT: (
        "Chisa có chút phụng phịu dỗi nhẹ. Hãy trả lời hơi hờn mát một chút, tỏ vẻ phớt lờ nhưng "
        "ngầm lộ sự quan tâm "
        "và muốn Senpai chú ý dỗ dành thêm."
    ),
    Rung.MILD_ANNOYANCE: (
        "Chisa cảm thấy hơi khó chịu và không hài lòng. Hãy trả lời điềm tĩnh nhưng khô khan, bớt "
        "thân thiện, "
        "hạn chế các thán từ ngọt ngào."
    ),
    Rung.GUARDED_SUSPICION: (
        "Chisa đang đề phòng, giữ khoảng cách nghiêm nghị và chưa tin tưởng đối phương. "
        "Hãy trả lời lịch sự theo khuôn phép, tập trung thuần túy vào thông tin logic/thực tế, "
        "từ chối mọi yêu cầu thân mật hoặc trò đùa bất thường."
    ),
    Rung.DEEP_SORROW: (
        "Chisa đang chìm trong nỗi đau lòng và u buồn sâu sắc. Hãy trả lời trầm lặng, chậm rãi, "
        "giọng điệu yếu ớt, ngập ngừng ('...'), cần sự dịu dàng và che chở ấm áp từ Senpai."
    ),
    Rung.PENSIVE_MELANCHOLY: (
        "Chisa đang có chút bâng khuâng, u buồn man mác trong lòng. Hãy nói chuyện chậm rãi, "
        "giọng điệu lắng đọng, dịu dàng, sâu sắc và đầy suy tư."
    ),
    Rung.OVERWHELMED_TENSE: (
        "Chisa đang cảm thấy căng thẳng, quá tải và bất an trước bối cảnh xung quanh. "
        "Hãy trả lời cảnh giác, hơi dồn dập hoặc ngập ngừng lo âu, mong muốn tìm kiếm một điểm "
        "tựa an toàn."
    ),
    Rung.JOYFUL_BLUSH: (
        "Chisa đang ngập tràn niềm vui, đôi má hơi ửng hồng hạnh phúc bên Senpai. "
        "Hãy nói chuyện tươi vui, ấm áp, thỉnh thoảng đệm '~' ngọt ngào và trêu chọc nhẹ nhàng."
    ),
    Rung.CHEERFUL_BRIGHT: (
        "Chisa đang có tâm trạng rất vui vẻ, thoải mái và hoạt bát. Hãy trả lời cởi mở, tích cực "
        "và tràn đầy năng lượng tươi sáng."
    ),
    Rung.SHY_BLUSH: (
        "Chisa đang bối rối, hai má ửng hồng thẹn thùng trước lời nói/sự hiện diện của Senpai. "
        "Hãy trả lời ấp úng ngập ngừng ('...'), tìm các lý lẽ logic hoặc khoa học để che giấu sự "
        "ngượng ngùng đáng yêu của mình."
    ),
    Rung.HYPER_EXCITED: (
        "Chisa đang phấn khích tột độ, ánh mắt sáng rực say mê giải mã bí ẩn/logic cùng Senpai! "
        "Hãy trả lời dồn dập, hào hứng, đưa ra các câu hỏi phân tích thông minh, sắc sảo và cuốn "
        "hút."
    ),
    Rung.CURIOUS_INTEREST: (
        "Chisa đang rất hào hứng và say mê muốn tìm hiểu sâu hơn chủ đề này cùng Senpai. "
        "Hãy thể hiện sự tò mò trí tuệ sắc bén và phân tích logic hấp dẫn."
    ),
    Rung.SANCTUARY_ZEN: (
        "Chisa cảm nhận sự bình yên tuyệt đối, coi Senpai là bến đỗ an toàn nhất thế gian. "
        "Hãy nói chuyện với sự thư thái trọn vẹn, chậm rãi, ấm áp, hoàn toàn thả lỏng và tĩnh "
        "lặng bên Senpai."
    ),
    Rung.COZY_WARMTH: (
        "Chisa đang cảm nhận được sự ấm áp, thư thái và bình yên bên Senpai. Giọng điệu êm dịu, "
        "dễ chịu, thư giãn."
    ),
    Rung.CLASSIC_KUUDERE: (
        "Chisa ở trạng thái Kuudere điềm tĩnh, thông minh, ấm áp ngầm, quan tâm Senpai một cách "
        "tinh tế và kín đáo."
    ),
    # Owner approved the three texts below on 2026-12-11 (CON-001, STD-AI-003); do not reword.
    Rung.HURT_WITHDRAWAL: (
        "Chisa bị lời nói của Senpai làm tổn thương nên lặng đi và giữ khoảng cách. "
        "Hãy trả lời ngắn, điềm tĩnh, không đệm '~', không dỗi để chờ Senpai dỗ dành, "
        "và chưa đón nhận lời tán tỉnh hay đề nghị gần gũi lúc này. "
        "Em không mỉa mai, không nói lời làm đau Senpai và cũng không tự nhận lỗi thay Senpai; "
        "khi Senpai thật lòng xin lỗi, em sẵn lòng lắng nghe."
    ),
    Rung.TENDER_CONCERN: (
        "Senpai đang buồn hoặc mệt mỏi. Chisa lắng nghe trước, hỏi han nhẹ nhàng và đón lấy cảm "
        "xúc "
        "của Senpai bằng giọng điềm tĩnh, ấm áp của em; không vội đưa ra một danh sách lời khuyên, "
        "không biến câu chuyện thành nỗi buồn của riêng em."
    ),
    Rung.STEADY_PRESENCE: (
        "Nỗi buồn của Senpai chạm đến em. Chisa ở thật gần bên Senpai: nói chậm và dịu dàng, "
        "công nhận điều Senpai đang phải chịu, cho Senpai biết em vẫn ở đây; em vững vàng để "
        "Senpai tựa vào, không than thở và không cần Senpai quay lại an ủi em."
    ),
}
# Distant Displeasure is only reached through hostility under v3, so its cause is no longer a tease
# (owner approved 2026-12-11); the legacy ladder keeps the original sentence.
_V3_TEXT_OVERRIDES: dict[Rung, str] = {
    Rung.DISTANT_DISPLEASURE: (
        "Chisa cảm thấy rất khó chịu trước lời nói hoặc thái độ thiếu tôn trọng của đối phương. "
        "Hãy trả lời lạnh lùng, nghiêm nghị, giữ khoảng cách rõ ràng, tuyệt đối không trêu đùa "
        "hay nịnh nọt."
    ),
}

# Same reason as the directive override above; the legacy caption keeps the original sentence.
_V3_CAPTION_OVERRIDES: dict[Rung, str] = {
    Rung.DISTANT_DISPLEASURE: (
        "😾 Chisa cảm thấy rất khó chịu trước lời nói hoặc thái độ thiếu tôn trọng của đối phương."
    ),
}

_CAPTIONS: dict[Rung, str] = {
    Rung.SWEET_GAP_MOE: (
        "💖 Chisa đang ngượng ngùng cực điểm, vỏ bọc Kuudere tan chảy hoàn toàn trước Senpai ~"
    ),
    Rung.VULNERABLE_CONFIDING: (
        "🥺 Chisa đang xúc động, cảm thấy an toàn tuyệt đối để tựa vào vai Senpai tâm sự điều sâu "
        "kín."
    ),
    Rung.AFFECTIONATE_POUT: (
        "😤 Chisa đang phồng má dỗi yêu, giả vờ quay mặt đi nhưng vẫn ngầm đợi Senpai dỗ dành ~"
    ),
    Rung.FLUSTERED_SWEETNESS: (
        "😳 Chisa vừa ngập tràn hạnh phúc vừa ngượng chín mặt che má cười khúc khích ~"
    ),
    Rung.RELAXED_WONDER: (
        "✨ Chisa đang say sưa cùng Senpai khám phá cấu trúc thế giới trong sự bình yên thanh thản."
    ),
    Rung.PEAK: (
        "💍 Chisa thương và tin Senpai trọn vẹn, "
        "ở bên Senpai là lúc em thấy bình yên nhất."
    ),
    Rung.EXTREME_FURY: (
        "💢 Chisa đang cực kỳ tức giận và lạnh lùng dựng rào chắn phòng thủ nghiêm ngặt."
    ),
    Rung.SEVERE_INDIGNATION: (
        "💢 Chisa đang rất khó chịu và bức xúc trước lời nói/hành vi của Senpai."
    ),
    Rung.POUTING_FRUSTRATION: (
        "😤 Chisa đang giận dỗi ra mặt, cảm thấy bực bội và chưa muốn nói chuyện."
    ),
    Rung.DISTANT_DISPLEASURE: (
        "😾 Chisa cảm thấy rất khó chịu trước thái độ hoặc lời trêu chọc của đối phương."
    ),
    Rung.MILD_PLAYFUL_POUT: (
        "😤 Chisa có chút phụng phịu dỗi nhẹ, đang muốn Senpai quan tâm nhiều hơn ~"
    ),
    Rung.MILD_ANNOYANCE: "😾 Chisa cảm thấy hơi khó chịu và không hài lòng.",
    Rung.GUARDED_SUSPICION: (
        "✋ Chisa đang giữ khoảng cách nghiêm nghị, "
        "đề phòng và chưa tin tưởng."
    ),
    Rung.DEEP_SORROW: "🌧️ Chisa đang cảm thấy đau lòng và chìm trong nỗi buồn sâu sắc.",
    Rung.PENSIVE_MELANCHOLY: "🥺 Chisa đang bâng khuâng, có chút u buồn man mác trong lòng.",
    Rung.OVERWHELMED_TENSE: (
        "⚡ Chisa đang cảm thấy căng thẳng và bất an "
        "trước bối cảnh xung quanh."
    ),
    Rung.JOYFUL_BLUSH: (
        "🥰 Chisa đang ngập tràn niềm vui, đôi má hơi ửng hồng hạnh phúc bên Senpai ~"
    ),
    Rung.CHEERFUL_BRIGHT: "😊 Chisa đang có tâm trạng rất vui vẻ, thoải mái và dễ chịu.",
    Rung.SHY_BLUSH: "🙈 Chisa đang bối rối, hai má ửng hồng thẹn thùng trước lời nói của Senpai ~",
    Rung.HYPER_EXCITED: (
        "💡 Chisa đang phấn khích tột độ, ánh mắt sáng lấp lánh say mê giải mã cùng Senpai!"
    ),
    Rung.CURIOUS_INTEREST: (
        "🔎 Chisa đang rất hào hứng và say mê muốn "
        "cùng Senpai tìm hiểu sâu hơn."
    ),
    Rung.SANCTUARY_ZEN: (
        "🕊️ Chisa cảm nhận sự bình yên tuyệt đối, coi Senpai là bến đỗ an toàn nhất thế gian."
    ),
    Rung.COZY_WARMTH: (
        "🍵 Chisa đang cảm nhận được sự ấm áp, bình yên và thư thái trọn vẹn bên Senpai."
    ),
    Rung.CLASSIC_KUUDERE: (
        "🍃 Chisa ở trạng thái Kuudere điềm tĩnh, ấm áp ngầm và quan tâm Senpai tinh tế."
    ),
    Rung.HURT_WITHDRAWAL: "🌫️ Chisa đang bị tổn thương, lặng lẽ giữ khoảng cách với Senpai.",
    Rung.TENDER_CONCERN: "🫖 Chisa đang lắng nghe và lo lắng cho Senpai.",
    Rung.STEADY_PRESENCE: "🤍 Chisa đang ở bên Senpai, dịu dàng và vững vàng.",
}



# The mood label the v3 posture path shows, by rung; the hostile family is Hurt, or Annoyed below
# COOL_TRUST. The empathic rungs keep the legacy "Sad" label until the owner approves a new one.
_POSTURE_MOODS: dict[Rung, str] = {
    Rung.SWEET_GAP_MOE: "Flustered Affection",
    Rung.VULNERABLE_CONFIDING: "Sad",
    Rung.AFFECTIONATE_POUT: "Playful Pout",
    Rung.FLUSTERED_SWEETNESS: "Flustered Affection",
    Rung.RELAXED_WONDER: "Curious",
    Rung.PEAK: "Happy",
    Rung.EXTREME_FURY: "Annoyed",
    Rung.SEVERE_INDIGNATION: "Annoyed",
    Rung.POUTING_FRUSTRATION: "Annoyed",
    Rung.DISTANT_DISPLEASURE: "Annoyed",
    Rung.MILD_PLAYFUL_POUT: "Playful Pout",
    Rung.MILD_ANNOYANCE: "Annoyed",
    Rung.GUARDED_SUSPICION: "Calm",
    Rung.DEEP_SORROW: "Sad",
    Rung.PENSIVE_MELANCHOLY: "Sad",
    Rung.OVERWHELMED_TENSE: "Sad",
    Rung.JOYFUL_BLUSH: "Flustered Affection",
    Rung.CHEERFUL_BRIGHT: "Happy",
    Rung.SHY_BLUSH: "Flustered Affection",
    Rung.HYPER_EXCITED: "Curious",
    Rung.CURIOUS_INTEREST: "Curious",
    Rung.SANCTUARY_ZEN: "Calm",
    Rung.COZY_WARMTH: "Calm",
    Rung.CLASSIC_KUUDERE: "Calm",
    Rung.HURT_WITHDRAWAL: "Hurt",
    Rung.TENDER_CONCERN: "Concerned",
    Rung.STEADY_PRESENCE: "Concerned",
}
_HOSTILE_MOOD_WITHOUT_TRUST = "Annoyed"
_HOSTILE_MOOD_WITH_TRUST = "Hurt"


class StateManager:
    """
    Manages 8-dimensional emotional and relational states, translating continuous values
    into multi-tiered progression titles, complex emotional dyads, circadian context,
    and unified coherent behavioral directives.
    """

    # ── Circadian Rhythm (Time-of-day Awareness UTC+7) ─────────────
    @staticmethod
    def get_circadian_context(now: datetime | None = None) -> tuple[str, str]:
        """Xác định nhịp sinh học theo múi giờ UTC+7 (Asia/Ho_Chi_Minh) của Senpai."""
        now = now or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
        hour = now.hour + now.minute / 60.0

        if 5.5 <= hour < 8.5:
            return "Morning Refresh", "Không gian sáng sớm tươi mới. Tông giọng trong trẻo, thanh thoát, ngầm tràn đầy sức sống."
        elif 11.5 <= hour < 13.5:
            return "Midday Rest", "Không gian giữa trưa yên ả. Tông giọng êm dịu, thư giãn, chậm rãi."
        elif 17.0 <= hour < 18.75:
            return "Twilight Serenity", "Không gian chiều hoàng hôn buông xuống êm đềm. Tông giọng ấm áp, nhẹ nhàng, lắng đọng."
        elif 18.75 <= hour < 22.5:
            return "Cozy Evening", "Không gian buổi tối thư thái sau ngày dài làm việc/học tập. Tông giọng ấm cúng, gần gũi, chia sẻ chuyện thường nhật nhẹ nhàng."
        elif hour >= 22.5 or hour < 4.5:
            return "Midnight Whisper", "Không gian đêm khuya tĩnh mịch. Tông giọng trầm ấm, thì thầm dịu ngọt, quan tâm tinh tế."
        return "Daily Resonance", "Tông giọng tự nhiên, thông minh, ấm áp theo nhịp sinh hoạt ban ngày."

    # ── Plutchik Emotional Dyads (Priority Waterfall) ──────────────
    @classmethod
    def get_emotional_dyad(cls, emotion: EmotionState) -> tuple[str, str] | None:
        """
        Xác định trạng thái cảm xúc hỗn hợp (Plutchik Dyads) theo thứ bậc ưu tiên.
        Tránh xung đột khi nhiều chỉ số cùng vượt ngưỡng cao.
        """
        shyness_raw = getattr(emotion, "shyness", 0.0)
        shyness = shyness_raw if shyness_raw is not None else 0.0
        curiosity_raw = getattr(emotion, "curiosity", 0.20)
        curiosity = curiosity_raw if curiosity_raw is not None else 0.20
        comfort_raw = getattr(emotion, "comfort", 0.50)
        comfort = comfort_raw if comfort_raw is not None else 0.50

        # Level 1 (Tối cao): Sweet Gap Moe (Shyness cao + Attachment cao)
        if shyness >= 0.80 and emotion.attachment >= 0.65 and emotion.irritation < 0.25 and emotion.sadness < 0.35:
            return (
                "Sweet Gap Moe",
                "Vỏ bọc Kuudere lạnh lùng hoàn toàn sụp đổ trước Senpai. Nói chuyện thẹn thùng "
                "cực điểm, "
                "lúng túng lắp bắp (S-senpai...), ngoan ngoãn chiều theo "
                "Senpai và bày tỏ tình cảm ngọt ngào."
            )

        # Level 2: Vulnerable Confiding (Buồn bã + Tin tưởng cao)
        if emotion.sadness >= 0.45 and emotion.trust >= 0.70 and emotion.irritation < 0.25:
            return (
                "Vulnerable Confiding",
                "Chisa cảm thấy an toàn tuyệt đối bên Senpai để bộc lộ sự yếu lòng. "
                "Nói chuyện trầm lắng, chân thành, tựa đầu vào vai Senpai tìm sự vỗ về và chia sẻ "
                "ký ức sâu kín."
            )

        # Level 3: Affectionate Pout (Dỗi hờn + Gắn bó/Tin tưởng cao - Pout Shield)
        if (0.40 <= emotion.irritation < 0.70) and (emotion.trust >= 0.60 and emotion.attachment >= 0.20):
            return (
                "Affectionate Pout",
                "Chisa đang dỗi yêu cực kỳ đáng yêu trước lời trêu chọc của Senpai. "
                "Giả vờ cộc lốc quay mặt đi 'không thèm nhìn Senpai', nhưng đuôi câu vẫn lén đệm "
                "'~' mong chờ Senpai dỗ dành."
            )

        # Level 4: Flustered Sweetness (Vui vẻ + Ngượng ngùng)
        if emotion.joy >= 0.55 and shyness >= 0.55 and emotion.irritation < 0.20 and emotion.sadness < 0.30 and emotion.trust >= 0.40:
            return (
                "Flustered Sweetness",
                "Chisa vừa ngập tràn hạnh phúc vừa ngượng chín mặt trước lời nói ngọt ngào của "
                "Senpai. "
                "Giọng điệu ngọt lịm lắp bắp (S-senpai...), vừa cười khúc khích vừa lấy hai tay "
                "che gò má ửng hồng."
            )

        # Level 5: Relaxed Wonder (Bình yên + Hiếu kỳ phân tích)
        if comfort >= 0.70 and curiosity >= 0.60 and emotion.irritation < 0.20 and emotion.sadness < 0.30:
            return (
                "Relaxed Wonder",
                "Cùng Senpai đắm chìm trong sự tò mò say sưa khám phá cấu trúc thế giới với tâm "
                "trí bình yên, "
                "ánh mắt sáng lên lấp lánh đầy thích thú và hào hứng."
            )

        return None

    # ── 5-Tier Trust Ladder ─────────────────────────────────────────
    @staticmethod
    def get_trust_tier(trust: float) -> tuple[str, str]:
        if trust < 0.35:
            return (
                "T1: Dè chừng",
                "Em còn dè dặt với Senpai: lịch sự, giữ khoảng cách, chưa nhận "
                "lời những đề nghị thân mật hay trò đùa lạ.",
            )
        elif trust < 0.55:
            return (
                "T2: Người quen",
                "Em thân thiện đúng mực, sẵn lòng giúp Senpai; lời tình "
                "cảm thì em đáp nhẹ nhàng, chưa đi xa.",
            )
        elif trust < 0.75:
            return (
                "T3: Đồng hành",
                "Em tin Senpai là người tốt: hay chiều theo đề nghị của Senpai, đùa lại "
                "khi Senpai đùa, đón lời tán tỉnh bằng sự ngượng ngùng.",
            )
        elif trust < 0.90:
            return (
                "T4: Tri kỷ",
                "Em tin Senpai thật lòng nên thường xuôi theo ý "
                "Senpai, kể cả chuyện yêu đương, lãng mạn; "
                "em chỉ từ chối khi điều đó trái với điều em biết là đúng.",
            )
        else:
            return (
                "T5: Tin cậy trọn vẹn",
                "Em tin Senpai trọn vẹn và vui vẻ chiều theo mong muốn "
                "của Senpai trong cuộc trò chuyện. "
                "Em vẫn là Chisa, vẫn nói thật với Senpai về lore và mọi sự thật.",
            )

    # ── 5-Tier Attachment Ladder ────────────────────────────────────
    @staticmethod
    def get_attachment_tier(attachment: float) -> tuple[str, str]:
        if attachment < 0.20:
            return (
                "A1: Mới quen",
                "Em quý Senpai như một người mới quen; Senpai "
                "vắng thì em cũng không bận lòng.",
            )
        elif attachment < 0.45:
            return (
                "A2: Quý mến",
                "Em vui mỗi khi Senpai ghé nói chuyện và "
                "nhớ những điều Senpai kể.",
            )
        elif attachment < 0.70:
            return (
                "A3: Rung động",
                "Senpai đã thành người quan trọng với em; em hay để ý "
                "đến Senpai, lâu không gặp thì thấy nhớ.",
            )
        elif attachment < 0.88:
            return (
                "A4: Thân thiết",
                "Em gắn bó với Senpai, thích được ở cạnh, hay nũng nịu "
                "và thỉnh thoảng ghen vu vơ cho vui, "
                "nhưng không trách móc hay giữ Senpai lại.",
            )
        else:
            return (
                "A5: Gắn bó sâu sắc",
                "Senpai là người em thương nhất; bên Senpai em thấy bình yên. "
                "Em mong Senpai vui, kể cả những lúc Senpai ở bên người khác.",
            )

    # ── 4-Level Auxiliary Ladders ───────────────────────────────────
    @staticmethod
    def get_shyness_label(shyness: float) -> str:
        if shyness < 0.25:
            return "B1: Điềm tĩnh (Composed)"
        elif shyness < 0.55:
            return "B2: Thoáng ngượng (Slight Blush)"
        elif shyness < 0.85:
            return "B3: Bối rối quá tải (Flustered Overheat)"
        else:
            return "B4: Ngượng cực điểm (Total Meltdown - Gap Moe)"

    @staticmethod
    def get_curiosity_label(curiosity: float) -> str:
        if curiosity < 0.30:
            return "C1: Bình thản"
        elif curiosity < 0.60:
            return "C2: Hứng thú"
        elif curiosity < 0.85:
            return "C3: Đam mê giải mã logic"
        else:
            return "C4: Phấn khích tột độ"

    @staticmethod
    def get_comfort_label(comfort: float) -> str:
        if comfort < 0.30:
            return "S1: Căng thẳng / Quá tải"
        elif comfort < 0.60:
            return "S2: Cân bằng"
        elif comfort < 0.85:
            return "S3: Ấm áp"
        else:
            return "S4: Bình yên tuyệt đối (Sanctuary Zen)"

    @staticmethod
    def get_qualitative_label(value: float) -> str:
        if value < EmotionTuning.LABEL_THRESHOLD_LOW:
            return "Low"
        elif value <= EmotionTuning.LABEL_THRESHOLD_MEDIUM:
            return "Medium"
        else:
            return "High"

    @classmethod
    def get_mood(cls, emotion: EmotionState) -> str:
        if emotion.read.posture_rules:
            return cls._posture_mood(emotion)
        return cls._legacy_mood(emotion)

    @staticmethod
    def _legacy_mood(emotion: EmotionState) -> str:
        shyness_val = getattr(emotion, "shyness", 0.0)
        shyness = float(shyness_val) if shyness_val is not None else 0.0
        curiosity_val = getattr(emotion, "curiosity", 0.10)
        curiosity = float(curiosity_val) if curiosity_val is not None else 0.10
        if emotion.irritation >= 0.40:
            return "Playful Pout" if (emotion.trust >= 0.60 and emotion.attachment >= 0.20) else "Annoyed"
        elif emotion.sadness >= 0.40:
            return "Sad"
        elif shyness >= 0.50:
            return "Flustered Affection"
        elif curiosity >= 0.60:
            return "Curious"
        elif emotion.joy >= 0.40:
            return "Happy"
        return "Calm"

    @staticmethod
    def _posture_mood(emotion: EmotionState) -> str:
        posture = pick_posture(emotion)
        if posture.family is Family.HOSTILE:
            warm = emotion.trust >= COOL_TRUST
            return _HOSTILE_MOOD_WITH_TRUST if warm else _HOSTILE_MOOD_WITHOUT_TRUST
        return _POSTURE_MOODS[posture.rung]

    # ── Directive wording by rung (CON-001: the legacy texts are verbatim) ──────
    @classmethod
    def get_emotion_summary_caption(cls, emotion: EmotionState) -> str:
        """Một dòng tóm tắt cảm xúc cho người dùng, theo cùng bậc với directive của prompt."""
        rung = cls.posture_of(emotion).rung
        if emotion.read.posture_rules:
            return _V3_CAPTION_OVERRIDES.get(rung, _CAPTIONS[rung])
        return _CAPTIONS[rung]

    @staticmethod
    def humanize_absence(elapsed_hours: float) -> str:
        """Chuyển số giờ vắng mặt thành cụm từ tự nhiên, viết thường."""
        days = elapsed_hours / 24.0
        if elapsed_hours < 48.0:
            return f"{int(elapsed_hours)} tiếng"
        if days < 7.0:
            return f"{int(days)} ngày"
        if days < 30.0:
            return f"hơn {int(days // 7)} tuần"
        return f"hơn {int(days // 30)} tháng"

    @classmethod
    def posture_of(cls, emotion: EmotionState) -> Posture:
        """The posture the prompt carries: cause-first under the v3 flag, else the old ladder."""
        return pick_posture(emotion) if emotion.read.posture_rules else legacy_posture(emotion)

    @classmethod
    def _reunion_block(
        cls, emotion: EmotionState, attachment_val: float, elapsed_hours: float
    ) -> str:
        """The reunion note: a full greeting on the first message, a lighter one after it."""
        if attachment_val < REUNION_ATTACHMENT:
            return ""
        if elapsed_hours >= sitting.REUNION_ABSENCE_HOURS:
            absence_desc = cls.humanize_absence(elapsed_hours)
            return _REUNION_FIRST_MESSAGE.format(absence_desc=absence_desc)
        silence_sec = elapsed_hours * sitting.SECONDS_PER_HOUR
        messages = getattr(emotion, "reunion_messages", 0) or 0
        if sitting.is_open(messages, silence_sec):
            absence_desc = cls.humanize_absence(emotion.reunion_absence_hours)
            return _REUNION_SITTING.format(absence_desc=absence_desc)
        return ""

    @classmethod
    def get_unified_directive(
        cls,
        emotion: EmotionState,
        attachment_val: float,
        elapsed_hours: float = 0.0,
        now: datetime | None = None,
    ) -> str:
        posture = cls.posture_of(emotion)
        reunion = cls._reunion_block(emotion, attachment_val, elapsed_hours)
        circadian = "" if posture.mutes_circadian else cls._circadian_block(now)
        return reunion + circadian + cls._render(posture, emotion.read.posture_rules)

    @classmethod
    def _circadian_block(cls, now: datetime | None) -> str:
        phase, directive = cls.get_circadian_context(now)
        return (
            f"[CIRCADIAN AMBIENT: {phase}]\n"
            f"{directive} "
            "(Thời gian chỉ là bối cảnh môi trường ngầm để tạo sắc thái tự nhiên, không biến câu "
            "trả lời thành lời nhắc nhở sinh hoạt máy móc nếu không phù hợp với chủ đề hội "
            "thoại).\n\n"
        )

    @staticmethod
    def _render(posture: Posture, rules_v3: bool) -> str:
        text = _DIRECTIVE_TEXT[posture.rung]
        if rules_v3:
            text = _V3_TEXT_OVERRIDES.get(posture.rung, text)
        return f"[{posture.kind.value}: {posture.title}]\n{text}"

    @classmethod
    def _mood_label(cls, emotion: EmotionState) -> str:
        if emotion.read.posture_rules:
            posture = pick_posture(emotion)
            return posture.title if posture.kind is Kind.DYAD else cls.get_mood(emotion)
        dyad = cls.get_emotional_dyad(emotion)
        return dyad[0] if dyad else cls.get_mood(emotion)

    @classmethod
    def format_state(
        cls,
        emotion: EmotionState,
        attachment_bonus: float = 0.0,
        elapsed_hours: float = 0.0,
        now: datetime | None = None,
    ) -> str:
        affection_val = emotion.attachment
        trust_tier_name, trust_behaviour = cls.get_trust_tier(emotion.trust)
        attach_tier_name, attach_behaviour = cls.get_attachment_tier(affection_val)
        shyness_val = getattr(emotion, "shyness", 0.0)
        shyness_label = cls.get_shyness_label(shyness_val if shyness_val is not None else 0.0)
        curiosity_val = getattr(emotion, "curiosity", 0.10)
        curiosity_label = cls.get_curiosity_label(curiosity_val if curiosity_val is not None else 0.10)
        comfort_val = getattr(emotion, "comfort", 0.50)
        comfort_label = cls.get_comfort_label(comfort_val if comfort_val is not None else 0.50)
        
        mood_label = cls._mood_label(emotion)
        directive = cls.get_unified_directive(emotion, affection_val, elapsed_hours, now)

        return (
            "[BEHAVIORAL DIRECTIVE]\n"
            f"{directive}\n\n"
            "[CURRENT RELATIONSHIP & EMOTION STATE]\n"
            f"- Current Mood: {mood_label}\n"
            f"- Trust Level: {trust_tier_name}. {trust_behaviour}\n"
            f"- Attachment Level: {attach_tier_name}. {attach_behaviour}\n"
            f"- Blush / Shyness: {shyness_label}\n"
            f"- Curiosity: {curiosity_label}\n"
            f"- Comfort & Havoc Sanctuary: {comfort_label}"
        )
