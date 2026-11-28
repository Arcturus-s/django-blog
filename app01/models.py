from django.db import models
from django.contrib.auth.models import AbstractUser
# Create your models here.

#用户表
class UserInfo(AbstractUser):
    phone = models.BigIntegerField(verbose_name='手机号', blank=True, null=True)
    avatar = models.FileField(upload_to='avatar/', default='avatar/default.jpg',verbose_name='头像')
    create_time = models.DateField(auto_now_add=True)
    #一对一个人站点表
    blog = models.OneToOneField('Blog',on_delete=models.CASCADE,null=True)


#个人站点表
class Blog(models.Model):
    site_title = models.CharField(max_length=32,verbose_name='站点标题')
    site_name = models.CharField(max_length=32,verbose_name='站点名称')

    #存放css文件和js文件
    site_theme = models.FileField(upload_to='site_theme/',verbose_name='站点样式',null=True)


#文章表
class Article(models.Model):
    title = models.CharField(max_length=32,verbose_name='文章标题')
    desc = models.CharField(max_length=255,verbose_name='文章简介')
    content = models.TextField(verbose_name='文章内容')
    create_time = models.DateField(auto_now_add=True)
    up_num = models.BigIntegerField(default=0,verbose_name='点赞数')
    down_num = models.BigIntegerField(default=0,verbose_name='点踩数')
    comment_num = models.BigIntegerField(default=0,verbose_name='评论数')

    #一对多个人站点
    blog = models.ForeignKey('Blog',on_delete=models.CASCADE,null=True)
    #一对多分类
    category = models.ForeignKey('Category',on_delete=models.CASCADE)
    #多对多标签
    tags = models.ManyToManyField('Tag')

#分类表
class Category(models.Model):
    #一对多个人站点
    blog = models.ForeignKey('Blog',on_delete=models.CASCADE)
    name = models.CharField(max_length=32,verbose_name='文章分类名')

#标签表
class Tag(models.Model):
    #一对多个人站点
    blog = models.ForeignKey('Blog',on_delete=models.CASCADE)
    name = models.CharField(max_length=32,verbose_name='文章标签名')

#点赞点踩表
class UpAndDown(models.Model):
    user = models.ForeignKey(to= "UserInfo",verbose_name='用户',on_delete=models.CASCADE)
    article = models.ForeignKey(to= "Article",verbose_name='文章',on_delete=models.CASCADE)
    is_up = models.BooleanField(verbose_name='点赞点踩')
    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user','article'],name='uniq_upanddown_user_article')
        ]

#评论表
class Comment(models.Model):
    user = models.ForeignKey(to= "UserInfo",on_delete=models.CASCADE)
    article = models.ForeignKey(to= "Article",on_delete=models.CASCADE)
    content = models.CharField(max_length=255,verbose_name='文章评论内容')
    create_time = models.DateTimeField(auto_now_add=True)
    #to = 'self',自关联，自己关联自己
    parent = models.ForeignKey('self',on_delete=models.CASCADE,null=True,verbose_name='父评论')