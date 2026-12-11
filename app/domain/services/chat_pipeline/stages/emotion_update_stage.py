import time
from typing import Callable, Optional

from app.domain.entities.emotion import EmotionMutation
from app.domain.interfaces.cache_provider import ICacheProvider
from app.domain.interfaces.repositories import IEmotionRepository
from app.domain.interfaces.session import IDbSession
from app.domain.services.chat_pipeline.context import ChatContext
from app.domain.services.chat_pipeline.stage import PipelineStage
from app.domain.services.emotion_engine import EmotionEngine
from app.domain.services.resona import sitting


class EmotionUpdateStage(PipelineStage):
    """
    Stage 8: Update individual emotion state based on sentiments and
    sync collective Server-Level Ambient State in shared environments.
    """
    def __init__(
        self,
        emotion_engine: EmotionEngine,
        emotion_repo_factory: Callable[[IDbSession], IEmotionRepository],
        cache_provider: Optional[ICacheProvider] = None,
    ):
        self.emotion_engine = emotion_engine
        self.emotion_repo_factory = emotion_repo_factory
        self.cache_provider = cache_provider

    async def process(self, context: ChatContext) -> ChatContext:
        emotion = context.emotion
        if emotion is None:
            raise RuntimeError("EmotionUpdateStage requires initialized emotion state.")

        tool_res = context.tool_res or {}
        sentiment_analysis = tool_res.get("sentiment") or tool_res.get("sentiment_analysis", {})
        user_sentiment = tool_res.get("user_sentiment", {})
        chisa_sentiment = tool_res.get("chisa_sentiment", {})
        
        is_positive = user_sentiment.get("is_positive", False)
        is_negative = user_sentiment.get("is_negative", False)
        is_rude = user_sentiment.get("is_rude", False)
        is_neutral = user_sentiment.get("is_neutral", True)
        
        chisa_sad = chisa_sentiment.get("is_sad", False)
        chisa_happy = chisa_sentiment.get("is_happy", False)
        chisa_annoyed = chisa_sentiment.get("is_annoyed", False)
        chisa_flustered = chisa_sentiment.get("is_flustered", False)
        
        # Read before the engine stamps the new time on the state.
        reunion = sitting.reunion_fields(emotion, int(time.time() * 1000))
        delta = self.emotion_engine.update(
            emotion,
            sentiment_analysis=sentiment_analysis,
            is_positive=is_positive,
            is_negative=is_negative,
            is_rude=is_rude,
            is_neutral=is_neutral,
            chisa_sad=chisa_sad,
            chisa_happy=chisa_happy,
            chisa_annoyed=chisa_annoyed,
            chisa_flustered=chisa_flustered
        )
        context.emotion_mutation = EmotionMutation(
            joy=delta.joy,
            sadness=delta.sadness,
            trust=delta.trust,
            irritation=delta.irritation,
            attachment=delta.attachment,
            shyness=delta.shyness,
            curiosity=delta.curiosity,
            comfort=delta.comfort,
            **reunion,
        )
        emotion_repo = self.emotion_repo_factory(context.session)
        emotion = await emotion_repo.apply_mutation(
            emotion.user_id,
            context.emotion_mutation,
            updated_at=emotion.updated_at,
        )
        context.emotion = emotion

        context.updated_emotions = {
            "joy": emotion.joy,
            "sadness": emotion.sadness,
            "trust": emotion.trust,
            "irritation": emotion.irritation,
            "attachment": emotion.attachment,
            "shyness": getattr(emotion, "shyness", 0.0),
            "curiosity": getattr(emotion, "curiosity", 0.20),
            "comfort": getattr(emotion, "comfort", 0.50),
        }

        return context
