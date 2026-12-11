from __future__ import annotations

"""
Task Queue & Priority Rate Limiter Service.

Provides background prioritized task queuing and non-blocking throttling
to protect Gemini API Free Tier rate limits (15 RPM / 1,500 RPD) and avoid freezing the server.
"""

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Callable, Awaitable, Optional

logger = logging.getLogger(__name__)

# Default throttle delay between AI exploration tasks (5 seconds)
DEFAULT_THROTTLE_DELAY_SECONDS = 5.0

# Priorities
PRIORITY_HIGH = 1    # Production crash / Sentry urgent error
PRIORITY_NORMAL = 2  # GitHub Issues / Standard maintenance task
PRIORITY_LOW = 3     # Housekeeping / Low priority


@dataclass(order=True)
class PrioritizedTaskItem:
    """Queue item ordered by priority (lower number = higher priority), then timestamp."""
    priority: int
    timestamp: float = field(compare=True)
    task_id: str = field(compare=False)


class TaskQueueWorker:
    """
    In-memory async prioritized queue worker with throttling rate-limiter
    and non-blocking error backoff.
    """

    def __init__(
        self,
        throttle_delay: float = DEFAULT_THROTTLE_DELAY_SECONDS,
        processor: Optional[Callable[[str], Awaitable[None]]] = None,
    ) -> None:
        self._queue: asyncio.PriorityQueue[PrioritizedTaskItem] = asyncio.PriorityQueue()
        self._throttle_delay = throttle_delay
        self._processor = processor
        self._worker_task: Optional[asyncio.Task] = None
        self._is_running = False

    def set_processor(self, processor: Callable[[str], Awaitable[None]]) -> None:
        """Set the async task processing callback function."""
        self._processor = processor

    async def enqueue(self, task_id: str, priority: int = PRIORITY_NORMAL) -> None:
        """
        Add a task ID to the prioritized execution queue.
        On Vercel serverless (VERCEL=1), background tasks are killed after response,
        so if a processor is registered it runs inline instead of queuing in-memory.
        """
        if os.getenv("VERCEL") and self._processor is not None:
            logger.info(
                "TaskQueue (serverless): Executing task_id=%s inline [Priority: %d].",
                task_id,
                priority,
            )
            await self._processor(task_id)
            return

        item = PrioritizedTaskItem(
            priority=priority,
            timestamp=time.time(),
            task_id=task_id,
        )
        await self._queue.put(item)
        logger.info(
            "TaskQueue: Enqueued task_id=%s [Priority: %d] (Queue depth: %d)",
            task_id,
            priority,
            self._queue.qsize(),
        )
        self.ensure_worker_started()

    def ensure_worker_started(self) -> None:
        """Start background worker loop if not already running."""
        if not self._is_running:
            self._is_running = True
            self._worker_task = asyncio.create_task(self._worker_loop())
            logger.info("TaskQueue: Started background prioritized queue worker.")

    async def _worker_loop(self) -> None:
        """Worker loop that dequeues and processes tasks with throttle delays."""
        while self._is_running:
            try:
                item: PrioritizedTaskItem = await self._queue.get()
                task_id = item.task_id
                logger.info(
                    "TaskQueue: Processing task_id=%s [Priority=%d] from queue...",
                    task_id,
                    item.priority,
                )

                if self._processor:
                    try:
                        await self._processor(task_id)
                    except Exception as err:
                        logger.error(
                            "TaskQueue: Execution error for task_id=%s: %s",
                            task_id,
                            err,
                            exc_info=True,
                        )

                self._queue.task_done()

                # Non-blocking rate-limiting throttle delay to respect Free Tier quota
                if self._throttle_delay > 0:
                    logger.info("TaskQueue: Throttling for %.1fs (Free Tier guardrail)...", self._throttle_delay)
                    await asyncio.sleep(self._throttle_delay)

            except asyncio.CancelledError:
                logger.info("TaskQueue: Worker loop cancelled.")
                break
            except Exception as err:
                logger.error("TaskQueue: Unexpected error in worker loop: %s", err, exc_info=True)
                # Avoid tight loop on unexpected failure
                await asyncio.sleep(1.0)

    async def stop(self) -> None:
        """Gracefully stop the background worker."""
        self._is_running = False
        if self._worker_task:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass


# Global singleton instance
task_queue = TaskQueueWorker()
