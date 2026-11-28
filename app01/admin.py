from django.contrib import admin

# Register your models here.

from app01 import models
admin.site.register(models.Article)
admin.site.register(models.Blog)
admin.site.register(models.Comment)
admin.site.register(models.Tag)
admin.site.register(models.UpAndDown)
admin.site.register(models.Category)