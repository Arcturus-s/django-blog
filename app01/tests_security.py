"""安全与逻辑修复的回归测试。

覆盖四类问题：
1. 富文本存储型 XSS（白名单清洗）
2. 登录验证码：空会话不崩、一码一用、有效期、开放重定向
3. 评论接口：方法限制、参数校验、文章存在性、长度、限速、计数一致
4. 资料修改：校验失败不落库；改密后会话不失效
"""
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from app01 import models, sanitizer
from app01.cache_utils import RANK_VERSION_KEY, SIDEBAR_CACHE_KEY  # noqa: F401

PAYLOAD = (
    '<p>正文第一段</p>'
    '<script>alert(1)</script>'
    '<img src=x onerror=alert(1)>'
    '<svg onload=alert(2)></svg>'
    '<a href="javascript:alert(3)">click</a>'
    '<a href="/ok/" onclick="alert(4)">ok</a>'
    '<iframe src="http://evil.example"></iframe>'
)


@override_settings(
    CACHES={
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'test-cache-security',
        }
    },
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class SanitizerUnitTest(SimpleTestCase):
    """纯函数级：不碰数据库。"""

    def test_dangerous_tags_removed_with_content(self):
        cleaned = sanitizer.clean_html(PAYLOAD)
        self.assertNotIn('<script', cleaned)
        self.assertNotIn('alert(1)', cleaned)          # script 里的内容被整段删除
        self.assertNotIn('<svg', cleaned)
        self.assertNotIn('<iframe', cleaned)

    def test_event_handlers_stripped(self):
        cleaned = sanitizer.clean_html(PAYLOAD)
        self.assertNotIn('onerror', cleaned)
        self.assertNotIn('onload', cleaned)
        self.assertNotIn('onclick', cleaned)

    def test_javascript_scheme_blocked(self):
        cleaned = sanitizer.clean_html(PAYLOAD)
        self.assertNotIn('javascript:', cleaned.lower())

    def test_allowed_markup_preserved(self):
        cleaned = sanitizer.clean_html(PAYLOAD)
        self.assertIn('<p>正文第一段</p>', cleaned)
        self.assertIn('/ok/', cleaned)                 # 正常链接保留
        self.assertTrue(sanitizer.looks_clean(cleaned))

    def test_control_chars_in_scheme_do_not_bypass(self):
        cleaned = sanitizer.clean_html('<a href="java\tscript:alert(1)">x</a>')
        self.assertNotIn('javascript:', cleaned.lower().replace('\t', ''))

    def test_html_to_text_strips_tags(self):
        text = sanitizer.html_to_text('<p>a<b>b</b></p>')
        self.assertEqual(text, 'a b')


@override_settings(
    CACHES={
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'test-cache-security',
        }
    },
    SECURE_SSL_REDIRECT=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
)
class SecurityTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.blog_a = models.Blog.objects.create(site_title='A', site_name='a')
        cls.blog_b = models.Blog.objects.create(site_title='B', site_name='b')
        cls.user_a = models.UserInfo.objects.create_user(
            blog=cls.blog_a, username='alice', password='pw12345678')
        cls.user_b = models.UserInfo.objects.create_user(
            blog=cls.blog_b, username='bob', password='pw12345678')
        cls.cat_a = models.Category.objects.create(name='默认', blog=cls.blog_a)
        cls.article_a = models.Article.objects.create(
            blog=cls.blog_a, title='A 的文章', desc='d', content='<p>a</p>', category=cls.cat_a)

    def setUp(self):
        cache.clear()

    # ---------- 文章详情 ----------
    def test_detail_unknown_user_returns_404(self):
        resp = self.client.get('/nosuchuser/article/1')
        self.assertEqual(resp.status_code, 404)

    def test_detail_unknown_article_returns_404(self):
        resp = self.client.get(f'/{self.user_a.username}/article/999999')
        self.assertEqual(resp.status_code, 404)

    def test_detail_ok(self):
        resp = self.client.get(f'/{self.user_a.username}/article/{self.article_a.id}')
        self.assertEqual(resp.status_code, 200)

    def test_detail_paginates_comments(self):
        for i in range(15):
            models.Comment.objects.create(
                user=self.user_b, article=self.article_a, content=f'c{i}')
        first = self.client.get(f'/{self.user_a.username}/article/{self.article_a.id}')
        self.assertEqual(len(first.context['comment_list']), 10)
        second = self.client.get(
            f'/{self.user_a.username}/article/{self.article_a.id}?page=2')
        self.assertEqual(len(second.context['comment_list']), 5)

    # ---------- 评论 ----------
    def test_comment_rejects_get(self):
        resp = self.client.get('/comment/')
        self.assertEqual(resp.status_code, 405)

    def test_comment_requires_login(self):
        resp = self.client.post('/comment/', {'article_id': self.article_a.id, 'content': 'hi'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['code'], 1001)

    def test_comment_rejects_empty_content(self):
        self.client.force_login(self.user_b)
        resp = self.client.post('/comment/', {'article_id': self.article_a.id, 'content': '   '})
        self.assertEqual(resp.status_code, 400)

    def test_comment_rejects_too_long(self):
        self.client.force_login(self.user_b)
        resp = self.client.post(
            '/comment/', {'article_id': self.article_a.id, 'content': 'x' * 300})
        self.assertEqual(resp.status_code, 400)

    def test_comment_on_missing_article_returns_404(self):
        self.client.force_login(self.user_b)
        resp = self.client.post('/comment/', {'article_id': 999999, 'content': 'hi'})
        self.assertEqual(resp.status_code, 404)

    def test_comment_rejects_non_numeric_article_id(self):
        self.client.force_login(self.user_b)
        resp = self.client.post('/comment/', {'article_id': 'abc', 'content': 'hi'})
        self.assertEqual(resp.status_code, 400)

    def test_comment_increments_counter(self):
        self.client.force_login(self.user_b)
        self.client.post('/comment/', {'article_id': self.article_a.id, 'content': 'hello'})
        self.article_a.refresh_from_db()
        self.assertEqual(self.article_a.comment_num, 1)
        self.assertEqual(models.Comment.objects.filter(article=self.article_a).count(), 1)

    def test_comment_rate_limited(self):
        self.client.force_login(self.user_b)
        codes = []
        for i in range(12):
            resp = self.client.post(
                '/comment/', {'article_id': self.article_a.id, 'content': f'c{i}'})
            codes.append(resp.status_code)
        self.assertEqual(codes[:10], [200] * 10)
        self.assertEqual(codes[10], 429)
        self.assertEqual(codes[11], 429)

    # ---------- 登录验证码 ----------
    def test_login_without_captcha_returns_json_not_500(self):
        """没访问 /get_code/ 就直接 POST：原实现 session.get('code').upper() 会 500"""
        resp = self.client.post('/login/', {'username': 'alice', 'password': 'pw12345678', 'code': ''})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['code'], 1003)

    def test_captcha_is_single_use(self):
        self.client.get('/get_code/')
        code = self.client.session['code']

        first = self.client.post(
            '/login/', {'username': 'alice', 'password': 'pw12345678', 'code': code})
        self.assertEqual(first.json()['code'], 0)

        self.client.logout()
        second = self.client.post(
            '/login/', {'username': 'alice', 'password': 'pw12345678', 'code': code})
        self.assertEqual(second.json()['code'], 1003)

    def test_captcha_expired(self):
        self.client.get('/get_code/')
        code = self.client.session['code']
        session = self.client.session
        session['code_time'] = 0        # 伪造一个很久以前签发的时间
        session.save()

        resp = self.client.post(
            '/login/', {'username': 'alice', 'password': 'pw12345678', 'code': code})
        self.assertEqual(resp.json()['code'], 1003)
        self.assertIn('过期', resp.json()['msg'])

    def _login(self, next_url=''):
        self.client.get('/get_code/')
        code = self.client.session['code']
        url = '/login/' + (f'?next={next_url}' if next_url else '')
        return self.client.post(url, {
            'username': 'alice', 'password': 'pw12345678', 'code': code})

    def test_login_rejects_offsite_next(self):
        resp = self._login('https://evil.example/steal')
        self.assertEqual(resp.json()['url'], '/home/')

    def test_login_accepts_same_host_next(self):
        resp = self._login('/backend/')
        self.assertEqual(resp.json()['url'], '/backend/')

    # ---------- 改密 ----------
    def test_password_change_keeps_session(self):
        self.client.force_login(self.user_a)
        resp = self.client.post('/set_password/', {
            'old_password': 'pw12345678',
            'new_password': 'brand-new-pass-9',
            'con_password': 'brand-new-pass-9',
        })
        self.assertEqual(resp.json()['code'], 0)
        # 会话没被踢：后台页仍是 200 而不是 302 跳登录
        self.assertEqual(self.client.get('/backend/').status_code, 200)

    def test_password_change_rejects_weak_password(self):
        self.client.force_login(self.user_a)
        resp = self.client.post('/set_password/', {
            'old_password': 'pw12345678',
            'new_password': '123',
            'con_password': '123',
        })
        self.assertEqual(resp.json()['code'], 1007)
        self.user_a.refresh_from_db()
        self.assertTrue(self.user_a.check_password('pw12345678'))

    # ---------- 资料修改 ----------
    def test_edit_user_does_not_write_on_invalid_phone(self):
        self.client.force_login(self.user_a)
        resp = self.client.post('/edit_user/', {
            'phone': '12345', 'email': 'a@b.com',
            'site_name': '新名字', 'site_title': '新标题',
        })
        self.assertEqual(resp.json()['code'], 1001)
        self.user_a.refresh_from_db()
        self.assertIsNone(self.user_a.phone)                 # 脏数据没落库
        self.assertEqual(models.Blog.objects.get(pk=self.blog_a.pk).site_name, 'a')

    def test_edit_user_accepts_valid_input(self):
        self.client.force_login(self.user_a)
        resp = self.client.post('/edit_user/', {
            'phone': '13800138000', 'email': 'a@b.com',
            'site_name': '新名字', 'site_title': '新标题',
        })
        self.assertEqual(resp.json()['code'], 0)
        self.user_a.refresh_from_db()
        self.assertEqual(self.user_a.phone, 13800138000)

    # ---------- 发文 XSS ----------
    def test_stored_xss_is_stripped(self):
        self.client.force_login(self.user_a)
        resp = self.client.post('/add_article/', {
            'title': 'xss 测试',
            'content': PAYLOAD,
            'category_id': self.cat_a.id,
        })
        self.assertEqual(resp.status_code, 302)

        article = models.Article.objects.get(title='xss 测试')
        self.assertNotIn('onerror', article.content)
        self.assertNotIn('<script', article.content)
        self.assertNotIn('javascript:', article.content.lower())
        self.assertIn('正文第一段', article.content)
        # 摘要来自纯文本，不应该包含标签
        self.assertNotIn('<', article.desc)
