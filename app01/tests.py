from django.core.cache import cache
from django.test import TestCase, override_settings

from app01 import models
from app01.cache_utils import RANK_VERSION_KEY, SIDEBAR_CACHE_KEY


# 测试用独立的内存缓存，避免真实 Redis 里的缓存影响断言
@override_settings(
    CACHES={
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'test-cache',
        }
    },
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class DeleteArticleTest(TestCase):
    def setUp(self):
        cache.clear()

    @classmethod
    def setUpTestData(cls):
        #准备造两个用户，各有一个站点，一篇文章
        cls.blog_a=models.Blog.objects.create(site_title='A',site_name='a')
        cls.blog_b=models.Blog.objects.create(site_title='B',site_name='b')

        cls.user_a=models.UserInfo.objects.create_user(blog=cls.blog_a,username='alice',password='pw123456')
        cls.user_b=models.UserInfo.objects.create_user(blog=cls.blog_b,username='bob',password='pw123456')

        cls.cat_a=models.Category.objects.create(name='默认',blog=cls.blog_a)
        cls.cat_b=models.Category.objects.create(name='默认',blog=cls.blog_b)

        cls.article_a=models.Article.objects.create(blog=cls.blog_a,title='A的文章',desc='A',content='a',category=cls.cat_a)
        cls.article_b=models.Article.objects.create(blog=cls.blog_b,title='B的文章',desc='B',content='b',category=cls.cat_b)

    def test_alice_cannot_delete_bob_article(self):
        # 执行+断言
        self.client.force_login(self.user_a)  #alice登录

        resp=self.client.post(f'/delete/article/{self.article_b.id}/')  #去删bob的文章

        self.assertEqual(resp.status_code,404)   #应该被拒
        self.assertTrue(
            models.Article.objects.filter(id=self.article_b.id).exists()   #文章还在
        )

    def test_password_should_be_hashed(self):
        self.assertTrue(self.user_a.password.startswith('pbkdf2_'))

    def test_get_method_rejected(self):
        #get删除->405,文章还在
        self.client.force_login(self.user_a) #alice登录
        resp=self.client.get(f'/delete/article/{self.article_a.id}/')
        self.assertEqual(resp.status_code,405)
        self.assertTrue(
            models.Article.objects.filter(id=self.article_a.id).exists()
        )

    def test_can_delete_own_article(self):
        self.client.force_login(self.user_b)
        resp=self.client.post(f'/delete/article/{self.article_b.id}/')
        self.assertEqual(resp.status_code,302)
        self.assertFalse(
            models.Article.objects.filter(id=self.article_b.id).exists()
        )

    def test_home_page_query_count(self):
        """首页 SQL 条数锁定在 7 条，防止 select_related 被删导致 N+1 回归"""
        cat=models.Category.objects.create(name='测试分类',blog=self.blog_b)
        # 先造够 25 篇，确保分页真的在翻（10 篇/页 → 3 页）
        models.Article.objects.bulk_create([
            models.Article(title=f'压测{i}',desc='A',content='a',category=cat,blog=self.blog_b)
            for i in range(25)
        ])

        # 7 = 1 COUNT + 1 取页 + 5 user_rank 榜单
        with self.assertNumQueries(7):
            resp=self.client.get(f'/home/')

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.context['page_obj'].object_list), 10)

    def test_home_page_cache_hit(self):
        """第二次访问命中缓存：只剩分页的 2 条 SQL"""
        self.client.get('/home/')

        with self.assertNumQueries(2):
            resp = self.client.get('/home/')

        self.assertEqual(resp.status_code, 200)

    def test_site_sidebar_cache_hit(self):
        """站点页侧边栏第二次访问应命中缓存"""
        resp = self.client.get(f'/{self.user_a.username}/')
        self.assertEqual(resp.status_code, 200)

        key = SIDEBAR_CACHE_KEY.format(blog_id=self.blog_a.id)
        self.assertIsNotNone(cache.get(key))

        # 再访问一次，侧边栏不应重新计算
        resp = self.client.get(f'/{self.user_a.username}/')
        self.assertEqual(resp.status_code, 200)

    def test_rank_version_bumped_after_vote(self):
        """点赞后排行榜版本号必须变化，旧缓存自然失效"""
        self.client.get('/home/')
        before = cache.get(RANK_VERSION_KEY)

        models.UpAndDown.objects.create(
            user=self.user_b, article=self.article_a, is_up=True
        )

        after = cache.get(RANK_VERSION_KEY)
        self.assertGreater(after, before)

    def test_sidebar_invalidated_after_article_create(self):
        """发文后侧边栏缓存必须被删除"""
        self.client.get(f'/{self.user_a.username}/')
        key = SIDEBAR_CACHE_KEY.format(blog_id=self.blog_a.id)
        self.assertIsNotNone(cache.get(key))

        cat = models.Category.objects.create(blog=self.blog_a, name='新增分类')
        models.Article.objects.create(
            title='新文章', desc='d', content='c',
            blog=self.blog_a, category=cat,
        )

        self.assertIsNone(cache.get(key))