import argparse
import asyncio
import json
from time import perf_counter

import httpx


async def run_request(
	client: httpx.AsyncClient,
	method: str,
	path: str,
) -> tuple[int, float]:
	started = perf_counter()
	response = await client.request(method, path)
	elapsed = perf_counter() - started
	return response.status_code, elapsed


async def run_benchmark(
	base_url: str,
	request_count: int,
	concurrency: int,
) -> dict[str, object]:
	limits = httpx.Limits(
		max_connections=concurrency,
		max_keepalive_connections=concurrency,
	)
	status_counts: dict[int, int] = {}
	elapsed_values: list[float] = []
	started = perf_counter()

	async with httpx.AsyncClient(base_url=base_url, limits=limits) as client:
		semaphore = asyncio.Semaphore(concurrency)

		async def bounded_request() -> tuple[int, float]:
			async with semaphore:
				return await run_request(client, "GET", "/health")

		results = await asyncio.gather(
			*(bounded_request() for _ in range(request_count))
		)

	total_elapsed = perf_counter() - started
	for status, elapsed in results:
		status_counts[status] = status_counts.get(status, 0) + 1
		elapsed_values.append(elapsed)

	sorted_elapsed = sorted(elapsed_values)
	p95_index = max(0, int(len(sorted_elapsed) * 0.95) - 1)
	return {
		"requestCount": request_count,
		"concurrency": concurrency,
		"statusCounts": status_counts,
		"successCount": status_counts.get(200, 0),
		"totalSeconds": round(total_elapsed, 4),
		"requestsPerSecond": round(request_count / total_elapsed, 2),
		"p95Seconds": round(sorted_elapsed[p95_index], 4),
	}


def main() -> None:
	parser = argparse.ArgumentParser(description="Run a local HTTP benchmark")
	parser.add_argument("--base-url", default="http://127.0.0.1:8000")
	parser.add_argument("--requests", type=int, default=100)
	parser.add_argument("--concurrency", type=int, default=10)
	args = parser.parse_args()

	if args.requests < 1:
		raise ValueError("request count must be at least 1")
	if args.concurrency < 1:
		raise ValueError("concurrency must be at least 1")

	result = asyncio.run(
		run_benchmark(
			args.base_url,
			args.requests,
			args.concurrency,
		)
	)
	print(json.dumps(result, indent=2))


if __name__ == "__main__":
	main()
