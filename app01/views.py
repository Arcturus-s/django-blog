import json
import random
import re

from django.core.exceptions import ValidationError
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q
from django.http import JsonResponse, HttpResponse
from django.shortcuts import render, redirect
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from app01 import models, sanitizer
from app01.cache_utils import invalidate_site_sidebar
from app01.models import Article
from app01.myform.regform import RegForm
from PIL import Image, ImageDraw, ImageFont
from io import BytesIO
from django.contrib import auth
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.db.models.functions import TruncMonth
from django.views.decorators.http import require_POST
from django.core.paginator import Paginator

COMMENT_PAGE_SIZE = 10        # 文章详情页每页评论数
COMMENT_MAX_LEN = 255         # 与 Comment.content.max_length 对齐
COMMENT_RATE_LIMIT = 10       # 同一用户每分钟最多评论条数
COMMENT_RATE_WINDOW = 60      # 限速窗口（秒）
CODE_EXPIRE_SECONDS = 180     # 图形验证码有效期（秒）


def home(request):
    keyword = request.GET.get('q','').strip()#去除空白
    article_queryset = Article.objects.all()
    if keyword:
        article_queryset = article_queryset.filter(Q(title__icontains=keyword) | Q(desc__icontains=keyword)| Q(content__icontains=keyword)).distinct()
    article_queryset = article_queryset.order_by('-up_num','id')
    paginator = Paginator(article_queryset.select_related('blog','blog__userinfo'), 10)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(request, 'home.html',locals())
# Create your views here.
def register(request):
    form_obj = RegForm()
    if request.method == 'POST':
        back_dict = {'code':0,'msg':''}
        form_obj = RegForm(request.POST)
        if form_obj.is_valid():
            #保存数据
            cleaned_data = form_obj.cleaned_data
            #去除确认密码
            cleaned_data.pop('confirm_password')
            file_obj = request.FILES.get('avatar')
            if file_obj:
                cleaned_data['avatar'] = file_obj
            #操作数据库，保存数据
            #**cleaned_data:以关键字参数给函数传参
            models.UserInfo.objects.create_user(**cleaned_data)
            back_dict['url'] = '/login/'
            return JsonResponse(back_dict)
        else:
            back_dict['code'] = 1001
            back_dict['msg'] = form_obj.errors
        return JsonResponse(back_dict)
    return render(request, 'register.html',locals())


def login(request):
    back_dict = {'code':0,'msg':''}
    if request.method != 'POST':
        return render(request, 'login.html')

    username = request.POST.get('username') or ''
    password = request.POST.get('password') or ''
    code = request.POST.get('code') or ''

    #验证码：pop 保证一码一用；再校验签发时间，防止猜中后重放
    expect_code = request.session.pop('code', None)
    issued_at = request.session.pop('code_time', None)
    if not expect_code or expect_code.upper() != code.upper():
        back_dict['code'] = 1003
        back_dict['msg'] = '验证码错误'
        return JsonResponse(back_dict)
    if not issued_at or timezone.now().timestamp() - float(issued_at) > CODE_EXPIRE_SECONDS:
        back_dict['code'] = 1003
        back_dict['msg'] = '验证码已过期，请刷新后重试'
        return JsonResponse(back_dict)

    #判断用户是否存在
    user_obj = auth.authenticate(request,username=username,password=password)
    if not user_obj:
        back_dict['code'] = 1002
        back_dict['msg'] = '用户名或密码错误'
        return JsonResponse(back_dict)

    #保存用户登录信息
    auth.login(request,user_obj)

    #next 必须校验同源，否则 next=https://evil.com 就是开放重定向
    target_url = request.GET.get('next')
    if target_url and url_has_allowed_host_and_scheme(
            target_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure()):
        back_dict['url'] = target_url
    else:
        back_dict['url'] = '/home/'
    return JsonResponse(back_dict)

def get_random():
    return random.randint(0, 255), random.randint(0, 255), random.randint(0, 255)

#Image:生成一张图片
#ImageDraw:能够在图片上涂画
#ImageFont:控制字体的样式
def get_code(request):
    img_obj = Image.new('RGB',(650,35),get_random())
    img_draw = ImageDraw.Draw(img_obj)
    img_font = ImageFont.truetype('static/111.ttf',30)
    io_obj = BytesIO()
    #生成验证码：5个随机的大写字母，小写字母或者数字
    code = ''
    for i in range(5):
        random_upper = chr(random.randint(65,90)) #随机获取一个大写字母
        random_lower = chr(random.randint(97,122)) #随机获取一个小写字母
        random_int = chr(random.randint(0,9)) #随机获取一个数字
        #从上面的三种情况随机获取一个
        tem = random.choice([random_upper,random_lower, random_int])

        #将字符写到图片上
        #text(位置，字符，字体颜色，字体样式)
        img_draw.text((100 * (i + 1),0),tem,get_random(), img_font)
        code+=tem
    request.session['code'] = code
    request.session['code_time'] = timezone.now().timestamp()
    #先保存图片对象
    img_obj.save(io_obj, 'PNG')
    #将图片读取出来
    data = io_obj.getvalue()
    response = HttpResponse(data, content_type='image/png')
    #验证码图片不能被浏览器或中间层缓存，否则同一个码会被反复使用
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response['Pragma'] = 'no-cache'
    return response

@login_required
def logout(request):
    auth.logout(request)
    return redirect('/login/')

@login_required
def set_password(request):
    back_dict = {'code':0,'msg':''}
    if request.method == 'POST':
        old_password = request.POST.get('old_password')
        new_password = request.POST.get('new_password')
        con_password = request.POST.get('con_password')
        #校验旧密码是否正确
        is_right = request.user.check_password(old_password)
        if is_right:
            if new_password == old_password:
                back_dict['code'] = 1004
                back_dict['msg'] = '新旧密码一致，请重新输入'
            elif new_password != con_password:
                back_dict['code'] = 1005
                back_dict['msg'] = '两次密码输入不一致，请重新输入'
            else:
                try:
                    validate_password(new_password, request.user)
                except ValidationError as exc:
                    back_dict['code'] = 1007
                    back_dict['msg'] = ' '.join(exc.messages)
                    return JsonResponse(back_dict)
                request.user.set_password(new_password)
                request.user.save()
                #改密后必须刷新会话里的认证哈希，否则当前会话立即失效被踢下线
                update_session_auth_hash(request, request.user)
        else:
            back_dict['code'] = 1006
            back_dict['msg'] = '原密码错误，请重新输入'

    return JsonResponse(back_dict)

def site(request,username,**kwargs):
    user_obj = models.UserInfo.objects.filter(username=username).select_related('blog').first()
    if not user_obj:
        #用户不存在，返回404页面
        return render(request, 'error.html',status=404)
    #获取当前用户所有文章
    blog = user_obj.blog
    article_queryset = models.Article.objects.filter(blog=blog)
    article_queryset = article_queryset.select_related('blog','blog__userinfo')
    if kwargs:
        conditon = kwargs.get('condition')
        param = kwargs.get('param')
        if conditon == 'category':
            article_queryset = article_queryset.filter(category_id=param)
        elif conditon == 'tag':
            article_queryset = article_queryset.filter(tags__id=param)
        else:
            year,month = param.split('-') #要求传参时必须要按照年-月传参
            article_queryset = article_queryset.filter(create_time__year=year,create_time__month=month)

    # 侧边栏的标签/分类/归档由 {% left_menu username %} 负责（带缓存），
    # 这里不再重复查询，否则每页白跑 3 条 SQL。

    return render(request,'site.html',locals())

def article_detail(request,username,article_id):
    user_obj = models.UserInfo.objects.filter(username=username).select_related('blog').first()
    if not user_obj or not user_obj.blog_id:
        #用户或站点不存在：统一 404，不再让 None.blog 抛 500
        return render(request, 'error.html', status=404)
    blog = user_obj.blog
    #同时满足用户名和文章id的这篇文章
    article_obj = models.Article.objects.filter(id=article_id,blog=blog).first()
    if not article_obj:
        return render(request, 'error.html', status=404)

    #评论分页：评论多了不能整表拉回模板
    comment_queryset = (models.Comment.objects.filter(article=article_obj)
                        .select_related('user')
                        .order_by('id'))
    paginator = Paginator(comment_queryset, COMMENT_PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(request,'article_detail.html',{
        'username': username,
        'blog': blog,
        'user_obj': user_obj,
        'article_obj': article_obj,
        'comment_list': page_obj.object_list,
        'page_obj': page_obj,
        'paginator': paginator,
    })

@require_POST
def up_or_down(request):
    back_dict = {'code':0,'msg':''}
    article_id = (request.POST.get('article_id') or '').strip()
    try:
        #前端传的是 JSON 字符串 'true'/'false'
        is_up = json.loads(request.POST.get('is_up'))
    except (TypeError, ValueError):
        return JsonResponse({'code':1005,'msg':'参数格式错误'}, status=400)
    if not article_id.isdigit():
        return JsonResponse({'code':1005,'msg':'参数格式错误'}, status=400)

    #1.判断用户是否登录
    if not request.user.is_authenticated:
        back_dict['code'] = 1004
        back_dict['msg'] = '请先<a href="/login/">登录</a>'
        return JsonResponse(back_dict)

    field = 'up_num' if is_up else 'down_num'
    article_obj = models.Article.objects.filter(id=int(article_id)).first()
    if not article_obj:
        return JsonResponse({'code':1001,'msg':'文章不存在'}, status=404)
    if article_obj.blog_id == request.user.blog_id:
        return JsonResponse({'code':1002,'msg':'不能给自己点赞'})

    try:
        with transaction.atomic():
            #先创建投票记录占位，唯一约束会挡住并发重复提交
            models.UpAndDown.objects.create(user=request.user,article=article_obj,is_up=is_up)
            models.Article.objects.filter(id=article_obj.id).update(**{field:F(field)+1})
    except IntegrityError:
        return JsonResponse({'code':1003,'msg':'你已经点过了'})

    return JsonResponse({'code':0,'msg':'点赞成功' if is_up else '点踩成功'})


def _comment_rate_limited(user_id):
    """固定窗口限速：同一用户每个窗口最多 COMMENT_RATE_LIMIT 条。

    放缓存而不是查数据库：每次评论只多一次内存/Redis 读写，不额外写库。
    关键点：TTL 只在 add（首次建键）时设置，后续用 incr 累加。
    若每次都用 set 重新写值，TTL 会被不断续期，低频持续评论的人会被永久限流。
    """
    key = f'rl:comment:{user_id}'
    # add 只在 key 不存在时成功：本次即为窗口内第 1 条，顺带写入 60 秒 TTL
    if cache.add(key, 1, COMMENT_RATE_WINDOW):
        return False
    try:
        used = cache.incr(key)
    except ValueError:
        # 极端情况下 key 刚好过期（add 与 incr 之间），重新开始计数
        cache.set(key, 1, COMMENT_RATE_WINDOW)
        return False
    return used > COMMENT_RATE_LIMIT


@require_POST
def comment(request):
    back_dict = {'code':0,'msg':''}

    if not request.user.is_authenticated:
        back_dict['code'] = 1001
        back_dict['msg'] = '用户未登录'
        return JsonResponse(back_dict)

    article_id = (request.POST.get('article_id') or '').strip()
    content = (request.POST.get('content') or '').strip()
    parent_id = (request.POST.get('parent_id') or '').strip()

    if not content:
        return JsonResponse({'code':1002,'msg':'评论内容不能为空'}, status=400)
    if len(content) > COMMENT_MAX_LEN:
        return JsonResponse({'code':1002,'msg':f'评论最多 {COMMENT_MAX_LEN} 字'}, status=400)
    if not article_id.isdigit():
        return JsonResponse({'code':1002,'msg':'文章参数错误'}, status=400)

    article_obj = models.Article.objects.filter(id=int(article_id)).first()
    if not article_obj:
        #文章已删除或 id 伪造：返回 404，而不是把外键 IntegrityError 变成 500
        return JsonResponse({'code':1004,'msg':'文章不存在'}, status=404)

    if _comment_rate_limited(request.user.id):
        return JsonResponse({'code':1005,'msg':'评论太频繁，请稍后再试'}, status=429)

    parent_obj = None
    if parent_id.isdigit():
        #父评论必须属于同一篇文章，否则可以挂到别人的文章下面
        parent_obj = models.Comment.objects.filter(id=int(parent_id), article=article_obj).first()

    with transaction.atomic():
        models.Comment.objects.create(
            user=request.user, article=article_obj, content=content, parent=parent_obj)
        models.Article.objects.filter(id=article_obj.id).update(comment_num=F('comment_num')+1)

    back_dict['msg'] = '评论成功'
    return JsonResponse(back_dict)

@login_required
def backend(request):
    user_obj = models.UserInfo.objects.filter(username=request.user.username).first()
    blog = user_obj.blog
    article_queryset = models.Article.objects.filter(blog=blog)
    category_queryset = models.Category.objects.filter(blog=blog)
    tag_queryset = models.Tag.objects.filter(blog=blog)
    comment_queryset = models.Comment.objects.filter(user=user_obj)
    return render(request,'backend/backend.html',locals())

@login_required
def add_article(request):
    user_obj = models.UserInfo.objects.filter(username=request.user.username).first()
    blog = user_obj.blog
    category_queryset = models.Category.objects.filter(blog=blog)
    tag_queryset = models.Tag.objects.filter(blog=blog)
    if request.method == "POST":
        title = request.POST.get('title')
        content = request.POST.get('content')
        category_id = request.POST.get('category_id')
        tag_list = request.POST.getlist('tags')
        #白名单清洗富文本：只放行允许的标签/属性，其余拆壳或连内容删除
        content = sanitizer.clean_html(content)
        desc = sanitizer.html_to_text(content)
        #保存数据
        article_obj=models.Article.objects.create(title=title,content=content,category_id=category_id,blog=blog,desc=desc)
        #添加文章和标签之间的关系
        #*tag_list:将列表当做位置参数传给函数
        article_obj.tags.add(*tag_list)
        return redirect('/backend/')
    return render(request,'backend/add_article.html',locals())

@login_required
def edit_article(request,article_id):
    user_obj = models.UserInfo.objects.filter(username=request.user.username).first()
    blog = user_obj.blog
    article_obj = models.Article.objects.filter(id=article_id,blog=blog).first()
    category_queryset = models.Category.objects.filter(blog=blog)
    tag_queryset = models.Tag.objects.filter(blog=blog)
    if request.method == "POST":
        title = request.POST.get('title')
        content = request.POST.get('content')
        category_id = request.POST.get('category_id')
        tag_list = request.POST.getlist('tags')
        content = sanitizer.clean_html(content)
        desc = sanitizer.html_to_text(content)
        models.Article.objects.filter(id=article_id,blog=blog).update(title=title,content=content,category_id=category_id,desc=desc)
        article_obj.tags.set(tag_list)
        invalidate_site_sidebar(blog.id)
        return redirect('/backend/')
    return render(request,'backend/edit_article.html',locals())

@login_required
@require_POST
def delete_article(request,article_id):
    delete_num,delete_obj=models.Article.objects.filter(id=article_id,blog_id=request.user.blog_id).delete()
    if delete_num:
        return redirect('/backend/')
    else:
        return render(request,'error.html',status=404)

@login_required
@require_POST
def delete_comment(request,comment_id):
    delete_num,delete_obj=models.Comment.objects.filter(id=comment_id,article__blog_id=request.user.blog_id).delete()
    if delete_num:
        return redirect('/backend/')
    else:
        return render(request, 'error.html',status=404)

@login_required
def edit_user(request):
    back_dict = {'code':0,'phone':'','email':''}
    if request.method != "POST":
        return JsonResponse(back_dict)

    phone = (request.POST.get('phone') or '').strip()
    email = (request.POST.get('email') or '').strip()
    site_name = request.POST.get('site_name')
    site_title = request.POST.get('site_title')
    site_theme = request.FILES.get('site_theme')

    #原实现校验失败后仍然写库：必须提前返回，绝不带脏数据落盘
    if not re.fullmatch(r'1[3-9]\d{9}', phone):
        back_dict['code'] = 1001
        back_dict['phone'] = '请输入正确的手机号格式'
        return JsonResponse(back_dict)
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[A-Za-z]{2,}', email):
        back_dict['code'] = 1002
        back_dict['email'] = '请输入正确的邮箱格式'
        return JsonResponse(back_dict)

    #操作数据库进行数据保存
    models.UserInfo.objects.filter(pk=request.user.pk).update(phone=phone,email=email)
    blog = models.Blog.objects.filter(userinfo__pk=request.user.pk).first()
    if blog is None:
        back_dict['code'] = 1003
        back_dict['msg'] = '站点不存在，请先创建个人站点'
        return JsonResponse(back_dict)

    if site_name:
        blog.site_name = site_name
    if site_title:
        blog.site_title = site_title
    if site_theme:
        blog.site_theme = site_theme #不能用update直接修改，会改变文件前缀
    blog.save()
    return JsonResponse(back_dict)

@login_required()
def set_avatar(request):
    username = request.user.username
    user_obj = models.UserInfo.objects.filter(username=username).first()
    if request.method == "POST":
        avatar = request.FILES.get('avatar')
        user_obj.avatar = avatar
        user_obj.save()
        return redirect('/home/')
    return render(request,'backend/set_avatar.html',locals())

