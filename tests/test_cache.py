import redis

from ocean.storage.cache.redis_cache import Cache

FRESH_TTL = 30 * 60


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class FakeRedis:
    """Just enough of redis.Redis: get/set with expiry, driven by the test clock."""

    def __init__(self, clock):
        self._clock = clock
        self._data = {}
        self.down = False

    def get(self, key):
        if self.down:
            raise redis.RedisError("down")
        item = self._data.get(key)
        if item is None or item[0] <= self._clock():
            return None
        return item[1]

    def set(self, key, value, ex):
        if self.down:
            raise redis.RedisError("down")
        self._data[key] = (self._clock() + ex, value)


def _cache(clock, fake):
    cache = Cache(url="redis://fake", clock=clock)
    cache._client = fake
    return cache


def test_redis_hit_does_not_extend_the_entry_past_its_ttl():
    clock = Clock()
    cache = _cache(clock, FakeRedis(clock))
    cache.set_json("weather:x", {"v": 1}, FRESH_TTL)

    clock.advance(10 * 60)
    assert cache.get_json("weather:x") == {"v": 1}  # a hit; used to copy it to memory for 6 h

    clock.advance(21 * 60)  # 31 min after the write: expired in Redis
    assert cache.get_json("weather:x") is None


def test_another_instance_entry_is_not_kept_in_memory():
    clock = Clock()
    fake = FakeRedis(clock)
    writer, reader = _cache(clock, fake), _cache(clock, fake)
    writer.set_json("weather:x", {"v": 1}, FRESH_TTL)

    assert reader.get_json("weather:x") == {"v": 1}
    clock.advance(FRESH_TTL + 1)
    assert reader.get_json("weather:x") is None


def test_stale_copy_outlives_the_fresh_one():
    clock = Clock()
    cache = _cache(clock, FakeRedis(clock))
    cache.set_json("weather:x", {"v": 1}, FRESH_TTL)
    cache.set_json("weather:x:stale", {"v": 1}, 6 * 3600)

    clock.advance(FRESH_TTL + 1)
    assert cache.get_json("weather:x") is None
    assert cache.get_json("weather:x:stale") == {"v": 1}


def test_memory_is_a_fallback_with_the_real_ttl_when_redis_fails():
    clock = Clock()
    fake = FakeRedis(clock)
    cache = _cache(clock, fake)
    cache.set_json("weather:x", {"v": 1}, FRESH_TTL)
    fake.down = True

    assert cache.get_json("weather:x") == {"v": 1}
    clock.advance(FRESH_TTL + 1)
    assert cache.get_json("weather:x") is None


def test_set_survives_a_redis_failure():
    clock = Clock()
    fake = FakeRedis(clock)
    fake.down = True
    cache = _cache(clock, fake)

    cache.set_json("weather:x", {"v": 1}, FRESH_TTL)

    assert cache.get_json("weather:x") == {"v": 1}
