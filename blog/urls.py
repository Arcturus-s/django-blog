"""
URL configuration for blog project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, re_path
from django.views.static import serve

from app01 import views
from blog import settings

urlpatterns = [
    path('admin/', admin.site.urls),
    path('register/', views.register, name='register'),
    path('login/',views.login),
    path('get_code/',views.get_code),
    path('home/',views.home),
    path('logout/',views.logout),
    path('set_password/',views.set_password),
    path('up_or_down/',views.up_or_down),
    path('comment/',views.comment),
    path('backend/',views.backend),
    path('add_article/',views.add_article),
    path('edit_user/',views.edit_user),
    path('set_avatar/',views.set_avatar),
    re_path(r'edit/article/(?P<article_id>\d+)/',views.edit_article,name='edit_article'),
    re_path(r'delete/article/(?P<article_id>\d+)/',views.delete_article,name='delete_article'),
    re_path(r'delete/comment/(?P<comment_id>\d+)/',views.delete_comment),

    #分类过滤：用户名/category/分类id
    #标签过滤：用户名/tag/标签id
    #月份过滤：用户名/archive/年-月
    re_path(r'(?P<username>\w+)/(?P<condition>category|tag|archive)/(?P<param>.*)',views.site),

    re_path(r'(?P<username>\w+)/article/(?P<article_id>\d+)',views.article_detail),
    re_path(r'^(?P<username>[A-Za-z0-9_\u4e00-\u9fa5]+)/$', views.site),
]

# 开发期让 Django 直接服务 MEDIA；生产环境必须交给 Nginx/CDN。
# 无条件挂载 serve 等于对外开放任意文件读取（可穿越到 media 目录之外）。
if settings.DEBUG:
    urlpatterns += [
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]
