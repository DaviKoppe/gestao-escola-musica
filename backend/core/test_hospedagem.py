from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.contrib.sessions.models import Session
from django.db import OperationalError
from django.test import Client, TestCase, override_settings

from .access import ADMIN, GRUPOS


@override_settings(
    ROOT_URLCONF="config.hosted",
    ALLOWED_HOSTS=["escola.invalid"],
    SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
    SECURE_SSL_REDIRECT=True,
    SESSION_COOKIE_SECURE=True,
    CSRF_COOKIE_SECURE=True,
)
class HospedagemTests(TestCase):
    def setUp(self):
        self.client = Client(
            enforce_csrf_checks=True, HTTP_HOST="escola.invalid",
            HTTP_X_FORWARDED_PROTO="https", HTTP_ORIGIN="https://escola.invalid",
        )

    def test_paginas_e_api_na_mesma_origem(self):
        with TemporaryDirectory() as pasta, self.settings(WHITENOISE_ROOT=Path(pasta)):
            Path(pasta, "index.html").write_bytes(b"<main>React</main>")
            for rota in ["/", "/login", "/dashboard", "/aulas?mes=2026-12", "/turmas"]:
                self.assertContains(self.client.get(rota), "React")
        for rota in ["/api/inexistente/", "/static/ausente.css", "/assets/ausente.js", "/dashboard/"]:
            self.assertEqual(self.client.get(rota).status_code, 404)
        for rota in ["/aulas/", "/turmas/", "/api/auth/me/"]:
            self.assertEqual(self.client.get(rota).status_code, 401)
        self.assertEqual(self.client.get("/admin/").status_code, 302)
        self.assertEqual(self.client.get("/login", HTTP_X_FORWARDED_PROTO="http").status_code, 301)
        self.assertEqual(self.client.get("/login", HTTP_HOST="outro.invalid").status_code, 400)

    def test_sessao_https_e_csrf(self):
        senha = token_urlsafe(24)
        user = User.objects.create_user("operador", password=senha)
        user.groups.add(Group.objects.get(name=GRUPOS[ADMIN]))
        csrf = self.client.get("/api/auth/csrf/").cookies["csrftoken"]
        self.assertTrue(csrf["secure"])
        dados = {"username": user.username, "senha": senha}
        login = "/api/auth/login/"
        self.assertEqual(self.client.post(login, dados).status_code, 403)
        resposta = self.client.post(login, dados, HTTP_X_CSRFTOKEN=csrf.value)
        self.assertEqual(resposta.status_code, 200)
        sessao = resposta.cookies["sessionid"]
        self.assertTrue(sessao["secure"] and sessao["httponly"])
        self.assertTrue(Session.objects.filter(pk=sessao.value).exists())
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 200)
        token = self.client.cookies["csrftoken"].value
        curso = {"nome": "Fictício"}
        self.assertEqual(self.client.post("/api/cursos/", curso).status_code, 403)
        self.assertEqual(self.client.post(
            "/api/cursos/", curso, HTTP_X_CSRFTOKEN=token, HTTP_ORIGIN="https://outra.invalid"
        ).status_code, 403)
        self.assertEqual(self.client.post("/api/cursos/", curso, HTTP_X_CSRFTOKEN=token).status_code, 201)
        self.assertEqual(self.client.post("/api/auth/logout/", HTTP_X_CSRFTOKEN=token).status_code, 204)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

    def test_saude_sem_detalhes_do_banco(self):
        self.assertEqual(self.client.get("/healthz").status_code, 204)
        with patch("config.urls.connection.cursor", side_effect=OperationalError("indisponível")):
            resposta = self.client.get("/healthz")
        self.assertEqual(resposta.status_code, 503)
        self.assertEqual(resposta.content, b"")
