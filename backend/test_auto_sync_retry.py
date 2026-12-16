import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from app.services import auto_sync


class RetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_recovers_and_keeps_retry_audit(self):
        action = AsyncMock(side_effect=[HTTPException(502, 'temporary'), HTTPException(504, 'timeout'), 'ok'])
        details = {}
        publish = AsyncMock()
        with patch.object(auto_sync.asyncio, 'sleep', AsyncMock()):
            result = await auto_sync.retry_read(action, AsyncMock(), details, publish, 'profile')
        self.assertEqual(result, 'ok')
        self.assertEqual(action.await_count, 3)
        self.assertEqual([row['delay_seconds'] for row in details['retries']], [10, 20])
        self.assertIsNone(details['retry'])
        self.assertEqual(publish.await_count, 2)

    async def test_retry_budget_is_bounded(self):
        action = AsyncMock(side_effect=HTTPException(502, 'temporary'))
        details = {}
        with patch.object(auto_sync.asyncio, 'sleep', AsyncMock()):
            with self.assertRaises(HTTPException):
                await auto_sync.retry_read(action, AsyncMock(), details, AsyncMock(), 'latest_list')
        self.assertEqual(action.await_count, 4)
        self.assertEqual(len(details['retries']), 3)
        self.assertIsNone(details['retry'])

    async def test_permanent_failure_is_not_retried(self):
        action = AsyncMock(side_effect=HTTPException(404, 'missing'))
        with patch.object(auto_sync.asyncio, 'sleep', AsyncMock()) as sleep:
            with self.assertRaises(HTTPException):
                await auto_sync.retry_read(action, AsyncMock(), {}, AsyncMock(), 'latest_video')
        self.assertEqual(action.await_count, 1)
        sleep.assert_not_awaited()

    async def test_stop_during_delay_prevents_another_request(self):
        action = AsyncMock(side_effect=HTTPException(502, 'temporary'))
        ensure = AsyncMock(side_effect=[None, auto_sync.SyncStopped()])
        with patch.object(auto_sync.asyncio, 'sleep', AsyncMock()):
            with self.assertRaises(auto_sync.SyncStopped):
                await auto_sync.retry_read(action, ensure, {}, AsyncMock(), 'profile')
        self.assertEqual(action.await_count, 1)

    async def test_cancellation_propagates_without_retry(self):
        action = AsyncMock(side_effect=asyncio.CancelledError())
        with self.assertRaises(asyncio.CancelledError):
            await auto_sync.retry_read(action, AsyncMock(), {}, AsyncMock(), 'profile')
        self.assertEqual(action.await_count, 1)
