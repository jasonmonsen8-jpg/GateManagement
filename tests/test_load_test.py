import asyncio

import httpx

from load_test import run_benchmark


def test_load_benchmark_summarizes_200_responses() -> None:
	def handler(request: httpx.Request) -> httpx.Response:
		return httpx.Response(200, request=request)

	transport = httpx.MockTransport(handler)
	original_async_client = httpx.AsyncClient

	class MockAsyncClient(original_async_client):
		def __init__(self, *args, **kwargs) -> None:
			kwargs["transport"] = transport
			super().__init__(*args, **kwargs)

	httpx.AsyncClient = MockAsyncClient
	try:
		result = asyncio.run(
			run_benchmark(
				"http://test.local",
				request_count=20,
				concurrency=4,
			)
		)
	finally:
		httpx.AsyncClient = original_async_client

	assert result["requestCount"] == 20
	assert result["concurrency"] == 4
	assert result["successCount"] == 20
	assert result["statusCounts"] == {200: 20}
