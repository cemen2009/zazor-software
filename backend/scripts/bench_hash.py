import asyncio
from statistics import mean
from time import perf_counter

from app.security import hash_password


async def main() -> None:
    samples_ms: list[float] = []
    for _ in range(5):
        started = perf_counter()
        await hash_password("benchmark-password-not-for-authentication")
        samples_ms.append((perf_counter() - started) * 1000)
    print(f"Argon2id hash mean: {mean(samples_ms):.1f} ms ({len(samples_ms)} samples)")


if __name__ == "__main__":
    asyncio.run(main())
