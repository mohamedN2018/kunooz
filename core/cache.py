"""RedisCache لا يُسقط الموقع إن تعطّل Redis: أي خطأ اتصال يُسجَّل ويُعامل كـ cache فارغ (fail-open).

بدون ذلك كان MaintenanceModeMiddleware (cache.get في كل طلب، ومنه /health) يحوّل أي انقطاع في Redis
إلى 500 على كل الصفحات فتُسحب الحاوية من الـ proxy.
"""
import logging

from django.core.cache.backends.redis import RedisCache

logger = logging.getLogger(__name__)


class SafeRedisCache(RedisCache):
    def _safe(self, name, fallback, *args, **kwargs):
        try:
            return getattr(super(), name)(*args, **kwargs)
        except Exception as exc:  # redis.exceptions.RedisError / OSError
            logger.warning('cache %s failed (Redis unavailable?): %s', name, exc)
            return fallback() if callable(fallback) else fallback

    def get(self, key, default=None, version=None):
        return self._safe('get', default, key, default, version)

    def set(self, key, value, *args, **kwargs):
        return self._safe('set', None, key, value, *args, **kwargs)

    def add(self, key, value, *args, **kwargs):
        return self._safe('add', True, key, value, *args, **kwargs)

    def delete(self, key, version=None):
        return self._safe('delete', False, key, version)

    def touch(self, key, *args, **kwargs):
        return self._safe('touch', False, key, *args, **kwargs)

    def has_key(self, key, version=None):
        return self._safe('has_key', False, key, version)

    def get_many(self, keys, version=None):
        return self._safe('get_many', dict, keys, version)

    def set_many(self, data, *args, **kwargs):
        return self._safe('set_many', list, data, *args, **kwargs)

    def delete_many(self, keys, version=None):
        return self._safe('delete_many', None, keys, version)

    def incr(self, key, delta=1, version=None):
        try:
            return super().incr(key, delta, version)
        except ValueError:
            raise
        except Exception as exc:
            logger.warning('cache incr failed (Redis unavailable?): %s', exc)
            return delta
