"""
写操作后统一处理缓存失效。
"""
from django.db.models.signals import m2m_changed, post_delete, post_save
from django.dispatch import receiver

from app01.cache_utils import bump_rank_version, invalidate_site_sidebar
from app01.models import Article, Category, Comment, Tag, UpAndDown


@receiver([post_save, post_delete], sender=Article)
def article_changed(sender, instance, **kwargs):
    bump_rank_version()
    invalidate_site_sidebar(instance.blog_id)


@receiver([post_save, post_delete], sender=Comment)
def comment_changed(sender, instance, **kwargs):
    bump_rank_version()


@receiver([post_save, post_delete], sender=UpAndDown)
def vote_changed(sender, instance, **kwargs):
    bump_rank_version()


@receiver([post_save, post_delete], sender=Category)
@receiver([post_save, post_delete], sender=Tag)
def taxonomy_changed(sender, instance, **kwargs):
    invalidate_site_sidebar(instance.blog_id)


@receiver(m2m_changed, sender=Article.tags.through)
def article_tags_changed(sender, instance, action, **kwargs):
    if action in ('post_add', 'post_remove', 'post_clear'):
        invalidate_site_sidebar(instance.blog_id)
