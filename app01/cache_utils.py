"""
缓存 key 与失效逻辑集中在这里，避免模板标签和 signals 各写一套。
"""
from django.core.cache import cache

RANK_VERSION_KEY = 'rank:version'
RANK_CACHE_TTL = 300

SIDEBAR_CACHE_KEY = 'site_sidebar:v1:{blog_id}'
SIDEBAR_TTL = 300


def get_rank_version():
    """读取排行榜缓存版本。第一次访问时初始化为 1。"""
    version = cache.get(RANK_VERSION_KEY)
    if version is None:
        # add 是原子的：并发时只有一个请求能写入成功
        cache.add(RANK_VERSION_KEY, 1, None)
        version = cache.get(RANK_VERSION_KEY) or 1
    return version


def bump_rank_version():
    """任何影响排行榜的写操作后调用，版本 +1，旧缓存自然不再被读取。"""
    try:
        cache.incr(RANK_VERSION_KEY)
    except ValueError:
        cache.set(RANK_VERSION_KEY, 1, None)


def invalidate_site_sidebar(blog_id):
    """删除某个站点侧边栏缓存。"""
    if blog_id:
        cache.delete(SIDEBAR_CACHE_KEY.format(blog_id=blog_id))
