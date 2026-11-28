from datetime import timedelta
from django.core.cache import cache

from django import template
from django.db.models import Count, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from app01 import models
from app01.cache_utils import (
    SIDEBAR_CACHE_KEY,
    SIDEBAR_TTL,
    get_rank_version,
)

register = template.Library()
RANK_CACHE_KEY = 'user_rank:v{version}:{limit}'
RANK_CACHE_TTL = 300

@register.inclusion_tag('left_menu.html')
def left_menu(username, blog_id=None):
    if blog_id is None:
        user_obj = models.UserInfo.objects.filter(username=username).only('id', 'blog_id').first()
        if not user_obj or not user_obj.blog_id:
            return {
                'username': username,
                'tag_list': [],
                'category_list': [],
                'date_list': [],
            }
        blog_id = user_obj.blog_id

    key = SIDEBAR_CACHE_KEY.format(blog_id=blog_id)
    data = cache.get(key)

    if data is None:
        # 1.获取当前用户的所有标签以及这个标签相关的文章数
        tag_list = (models.Tag.objects.filter(blog_id=blog_id).annotate(count_num=Count('article__id'))
                    .values_list('name', 'count_num', 'id'))

        # 2.获取当前用户的所有分类以及分类下的文章数
        category_list = (models.Category.objects.filter(blog_id=blog_id).annotate(count_num=Count('article__id'))
                         .values_list('name', 'count_num', 'id'))

        # 3.根据日期对象下的月份进行分组获取每个月的文章数
        date_list = (models.Article.objects.filter(blog_id=blog_id)
                     .annotate(month=TruncMonth('create_time'))
                     .values('month').annotate(count_num=Count('id'))
                     .values_list('month', 'count_num'))

        data = {
            'tag_list': list(tag_list),
            'category_list': list(category_list),
            'date_list': list(date_list),
        }
        cache.set(key, data, SIDEBAR_TTL)

    return {'username': username, **data}

@register.inclusion_tag('rank_board.html')
def user_rank(limit=8):
    key = RANK_CACHE_KEY.format(version=get_rank_version(), limit=limit)
    cached = cache.get(key)
    if cached is not None:
        return cached
    #用户排行榜；发表文章数量榜/获赞榜/活跃度
    base = models.UserInfo.objects.filter(is_active=True,blog__isnull=False)
    #发表文章数量榜:统计每个用户发表了多少文章
    # 只取渲染需要的字段，缓存 dict 而不是 Model 对象
    article_rank = list(
        base.values('id', 'username')
        .annotate(count_num=Count('blog__article', distinct=True))
        .filter(count_num__gt=0)
        .order_by('-count_num', 'id')[:limit]
    )

    #获赞榜
    like_rank = list(
        base.values('id', 'username')
        .annotate(score=Sum('blog__article__up_num'))
        .filter(score__gt=0)
        .order_by('-score', 'id')[:limit]
    )

    #活跃度:最近30天的发表文章数*3+评论数*1
    since=timezone.now()-timedelta(days=30)
    article_rows=(models.Article.objects.filter(create_time__gte=since,blog__isnull=False)#最近30天的所有文章
                 .values('blog__userinfo__id')#根据用户id分组
                 .annotate(count_num=Count('id')) #计算每个用户发表了多少文章
                 )

    # [
    # {‘blog__userinfo_id’:1,'count_num':5}
    # {‘blog__userinfo_id’:2,'count_num':6}
    # {‘blog__userinfo_id’:3,'count_num':7}
    # ]

    article_cnt={row["blog__userinfo__id"]:row['count_num'] for row in article_rows}
    #{用户id:文章数}

    comment_rows=(models.Comment.objects.filter(create_time__gte=since)
                  .values('user_id')
                  .annotate(count_num=Count('id'))
                  )

    # [
    # {‘user_id’:1,'count_num':5}
    # {‘user_id’:2,'count_num':6}
    # {‘user_id’:3,'count_num':7}
    # ]

    comment_cnt = {row["user_id"]: row['count_num'] for row in comment_rows}
    #{用户id:评论数}

    scores={}
    for uid,cnt in article_cnt.items():
        scores[uid]=scores.get(uid,0)+cnt*3

    for uid,cnt in comment_cnt.items():
        scores[uid]=scores.get(uid,0)+cnt*1

    top_ids=[uid for uid,_ in sorted(scores.items(),key=lambda x:-x[1])][:limit]
    #top_id=[用户id1,用户id2,用户id3]

    user_map = {u.id: u.username for u in models.UserInfo.objects.filter(id__in=top_ids).only('id', 'username')}
    #user_map={用户id1:<用户对象>,用户id2:<用户对象>,用户id3:<用户对象>}

    active_rank = [
        {'username': user_map[uid], 'score': scores[uid]}
        for uid in top_ids if uid in user_map
    ]

    data = {
        'article_rank': article_rank,
        'like_rank': like_rank,
        'active_rank': active_rank,
    }
    cache.set(key, data, RANK_CACHE_TTL)
    return data