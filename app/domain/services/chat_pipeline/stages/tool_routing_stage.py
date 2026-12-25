from collections.abc import Callable

from app.domain.interfaces.cache_provider import ICacheProvider
from app.domain.interfaces.repositories import IConversationRepository, IEmotionRepository
from app.domain.interfaces.session import IDbSession
from app.domain.services.chat_pipeline.context import ChatContext
from app.domain.services.chat_pipeline.stage import PipelineStage
from app.domain.services.intent_classifier import ChatIntent
from app.domain.services.tool_router import LLMToolRouter
from app.shared.utils.logger import get_logger

log = get_logger(__name__)

class ToolRoutingStage(PipelineStage):
    """
    Stage 3: Check for System Actions (Tầng 2 - LLM Tool Router)
    """
    def __init__(
        self,
        tool_router: LLMToolRouter,
        cache: ICacheProvider,
        conv_repo_factory: Callable[[IDbSession], IConversationRepository],
        emotion_repo_factory: Callable[[IDbSession], IEmotionRepository],
    ):
        self.tool_router = tool_router
        self.cache = cache
        self.conv_repo_factory = conv_repo_factory
        self.emotion_repo_factory = emotion_repo_factory

    async def process(self, context: ChatContext) -> ChatContext:
        if context.is_cached_answer:
            return context
            
        tool_output_msg = None
        tool_name = "none"
        tool_score = 0.0
        tool_res = None
        
        conv_repo = self.conv_repo_factory(context.session)
        emotion_repo = self.emotion_repo_factory(context.session)

        if ChatIntent.SYSTEM_ACTION in context.intents:
            target_query = context.rewritten_query or context.cleaned_query or context.user_message
            tool_res = await self.tool_router.execute(
                user_message=target_query,
                user_id=context.user_id,
                query_vector=context.query_vector,
                history=context.history,
                conv_repo=conv_repo,
                emotion_repo=emotion_repo,
                cache=self.cache,
                session=context.session
            )
            raw_tool_name = tool_res.get("tool", "none")
            raw_tool_score = tool_res.get("score", 0.0)

            # If tool selected is web_search, delegate to RAGStage / ThinkingLoopAgent to prevent duplicate search
            if raw_tool_name == "web_search":
                log.info("ToolRouter identified web_search; delegating to RAGStage ThinkingLoop for unified iterative retrieval")
                tool_output_msg = None
                tool_name = "none"
                tool_score = 0.0
                context.needs_web_search = True
            else:
                tool_output_msg = tool_res.get("message")
                tool_name = raw_tool_name
                tool_score = raw_tool_score
                log.info(
                    "Tool executed from SYSTEM_ACTION intent",
                    has_tool_result=bool(tool_res),
                    query_chars=len(target_query or ""),
                )

        context.tool_output_msg = tool_output_msg
        context.tool_name = tool_name
        context.tool_score = tool_score
        context.tool_res = tool_res

        return context
