from django.urls import path

from . import views

app_name = "clientes"

urlpatterns = [
    path("", views.lista, name="lista"),
    path("novo/", views.novo, name="novo"),
    path("painel/", views.painel, name="painel"),
    path("<int:pk>/", views.detalhe, name="detalhe"),
    path("<int:pk>/conexao/", views.conexao, name="conexao"),
    path("<int:pk>/agendamentos/", views.agendamentos, name="agendamentos"),
    path("<int:pk>/ajustes/", views.ajustes, name="ajustes"),
    path("<int:pk>/apagar/", views.apagar, name="apagar"),
]
