"""Integration loop. Device construction and broker binding stay external."""


def supervise(executor, shutdown):
    try:
        while not shutdown.wait(min(0.05, executor.ttl / 4)):
            executor.tick()
    finally:
        executor.abort()
