"""Identificação de frameworks e rotas só a partir de fontes em memória."""
import unittest

from baliza.frameworks import detect, routes


class Frameworks(unittest.TestCase):
    def labels(self, path, text):
        return {row["name"] for row in detect({path: text})}

    def test_deckflow_uses_distinct_evidence_and_stable_names(self):
        files = {
            "src/app/(app)/clientes/[id]/page.tsx": "export default async function Client() {}",
            "src/lib/auth.ts": 'import { cookies } from "next/headers";',
            "package.json": '{\n"dependencies": {\n"react":"19", "next":"15", "@prisma/client":"6"},\n'
                            '"devDependencies":{"tailwindcss":"3"}}',
            "prisma/schema.prisma": 'datasource db {\n  provider = "sqlite"\n  url = env("DATABASE_URL")\n}',
        }
        result = detect(files)
        self.assertEqual(result, detect(dict(reversed(list(files.items())))))
        self.assertEqual([item["name"] for item in result],
                         ["Next.js", "Prisma", "React", "SQLite", "Tailwind CSS"])
        self.assertEqual(result[0]["path"], "package.json")
        self.assertEqual(result[0]["line"], 3)
        self.assertEqual(result[3]["line"], 2)
        for item in result:
            self.assertTrue(item["reason"])
            self.assertEqual(set(item), {"name", "line", "path", "reason"})

    def test_framework_families_from_source(self):
        cases = [
            ("src/a.ts", 'import { Controller } from "@nestjs/common";', "NestJS"),
            ("index.cjs", "const app = require('express')();", "Express"),
            ("index.mjs", 'import fastify from "fastify";', "Fastify"),
            ("index.js", "const Router = require('@koa/router')", "Koa"),
            ("app.py", "from fastapi.routing import APIRouter", "FastAPI"),
            ("apps/main.py", "import flask as f", "Flask"),
            ("src/app/api/items/route.ts", "export const GET = handler", "Next.js"),
            ("app/page.jsx", "export default Home", "Next.js"),
            ("src/client.tsx", "import React from 'react'", "React"),
            ("vite.config.ts", "export default defineConfig({})", "Vite"),
            ("src/main.ts", 'import { Component } from "@angular/core"', "Angular"),
            ("lib/app.dart", "import 'package:flutter/material.dart';", "Flutter"),
            ("src/routes/about/+page.svelte", "<p>Hello</p>", "SvelteKit"),
            ("nuxt.config.ts", "export default defineNuxtConfig({})", "Nuxt"),
            ("app/pages/inicio.vue", "<template>Olá</template>", "Nuxt"),
            ("src/worker.ts", 'import { getFirestore } from "firebase-admin/firestore";', "Firebase"),
            ("api.cs", "using Microsoft.AspNetCore.Mvc;", "ASP.NET Core"),
            ("Api.java", "import org.springframework.boot.SpringApplication;", "Spring Boot"),
            ("Api.java", "import org.springframework.web.bind.annotation.GetMapping;", "Spring Web"),
            ("routes.go", 'package http\nimport (\n "net/http"\n)', "Go net/http"),
            ("gin.go", 'import "github.com/gin-gonic/gin"', "Gin"),
            ("src/main.rs", "use axum::{Router,routing::get};", "Axum"),
            ("src/runtime.hpp", "class RuntimeBridge { int run(); };", "Bridge C++"),
            ("routes/api.php", r"<?php use Illuminate\Support\Facades\Route;", "Laravel"),
            ("lib/api/sema_contract_bridge.dart", "Future<String> getName() async {}", "Bridge Sema"),
            ("lib/sema_consumer_bridge.ts", "export function semaReady() {}", "Bridge Sema"),
        ]
        for path, text, expected in cases:
            with self.subTest(path=path):
                self.assertIn(expected, self.labels(path, text))

    def test_dependency_manifests(self):
        for path, text, expected in [
            ("frontend/package.json", '{"dependencies":{"@sveltejs/kit":"*"}}', "SvelteKit"),
            ("firebase.json", '{"functions":{"source":"functions"}}', "Firebase"),
            ("angular.json", '{"projects":{}}', "Angular"),
            ("service/requirements-dev.txt", "Flask==3.0", "Flask"),
            ("service/pyproject.toml", '[project]\ndependencies=["fastapi[standard]>=1"]', "FastAPI"),
            ("service/pyproject.toml", '[tool.poetry.dependencies]\nFlask="^3.0"', "Flask"),
            ("service/Cargo.toml", '[dependencies]\naxum = "0.8"', "Axum"),
            ("composer.json", '{"require":{"laravel/framework":"^11"}}', "Laravel"),
            ("pom.xml", "<groupId>org.springframework.boot</groupId>", "Spring Boot"),
            ("backend.csproj", '<Project Sdk="Microsoft.NET.Sdk.Web"/>', "ASP.NET Core"),
            ("go.mod", "require github.com/gin-gonic/gin v1.10", "Gin"),
            ("pubspec.yaml", "dependencies:\n  flutter:\n    sdk: flutter", "Flutter"),
        ]:
            with self.subTest(path=path):
                self.assertIn(expected, self.labels(path, text))

    def test_ambiguous_names_comments_and_quoted_code_do_not_claim_frameworks(self):
        self.assertEqual(detect({
            "style.css": "/* @angular/core */", "README.md": "import express from 'express';",
            "server.js": """// import next from 'next'
                /* require("koa") */
                const text = "import 'fastify'";
                const message = `require("express")`;
                export const app = 'Next.js';
            """,
            "ui.tsx": 'import ReactLike from "react-like";',
            "src/pages/Home.tsx": "export default Home",
            "package.json": '{"name":"next","scripts":{"dev":"next dev"}}',
            "demo.py": '# import flask\nfrom .fastapi import demo\nx = "import fastapi"',
            "app/page.tsx": '// export default Home',
            "schema.prisma": '// provider = "sqlite"',
            "data.cs": 'string text = "Microsoft.AspNetCore";',
            "go.mod": "// require github.com/gin-gonic/gin v1.10",
            "project.rs": '// use axum::Router;',
        }), [])

    def test_invalid_config_does_not_mask_evidence_in_other_files(self):
        self.assertEqual([r["name"] for r in detect({
            "package.json": '{"dependencies":', "pyproject.toml": "[tool", "Cargo.toml": "",
            "server.ts": "import express from 'express'", "src/legacy.py": "import fastapi(",
        })], ["Express"])

    def test_reference_points_at_dependency_instead_of_a_project_with_same_name(self):
        config = '{"name": "next",\n"dependencies": {\n "next": "15"}}'
        self.assertEqual(detect({"package.json":config})[0]["line"], 3)
        pubspec = 'environment:\n  sdk: "^3"\ndependencies:\n  flutter:\n    sdk: flutter'
        self.assertEqual(detect({"pubspec.yaml":pubspec})[0]["line"], 5)


class Routes(unittest.TestCase):
    def test_next_views_normalize_groups_slots_and_parameter_segments(self):
        cases = [
            ("src/app/page.tsx", "/"),
            ("app/(painel)/clientes/[id]/page.jsx", "/clientes/{id}"),
            ("app/(painel)/@preview/[[...slug]]/page.tsx", "/{slug}"),
            ("apps/store/src/app/comprovantes/[...ref]/page.js", "/comprovantes/{ref}"),
            ("packages/app/src/app/checkout/page.tsx", "/checkout"),
            ("src/pages/index.tsx", "/"),
            ("pages/products/[sku]/index.jsx", "/products/{sku}"),
            ("pages/users/[id].tsx", "/users/{id}"),
        ]
        for path, expected in cases:
            with self.subTest(path=path):
                self.assertEqual(routes(path, "// Resumo\nexport default function Page() {}"),
                                 [{"method": "VIEW", "route": expected, "line": 2}])

    def test_next_api_handlers_and_reexports(self):
        code = ("// export const DELETE = x;\nexport async function GET() {}\n"
                "export const POST = async () => {};\nexport { put as PUT, PATCH };\n"
                "function OPTIONS() {}\nexport function GETTING() {}")
        result = routes("src/app/api/(ops)/[id]/route.ts", code)
        self.assertEqual(result, [dict(method=m, line=n, route="/api/{id}")
                                  for m, n in [("GET", 2), ("POST", 3), ("PATCH", 4), ("PUT", 4)]])
        self.assertEqual(routes("src/pages/api/checkout.ts", "export default handler"),
                         [dict(method="ANY", route="/api/checkout", line=1)])

    def test_helpers_are_not_endpoints(self):
        for path in ("src/app/_internal/page.tsx", "src/app/layout.tsx", "pages/_document.tsx",
                     "pages/_app.tsx", "app/goods/loading.js", "src/app/login/form.tsx",
                     "app/error.tsx", "app/products/route.ts", "pages/item.d.ts"):
            with self.subTest(path=path):
                self.assertFalse(routes(path, "export default function helper() {}"))
        self.assertFalse(routes("app/page.js", "const text = 'export default page'"))
        self.assertFalse(routes("app/page.tsx", "export {default as Shell} from './Shell'"))
        self.assertFalse(routes("src/app/api/test/route.ts", "/*export function GET() {}*/"))
        self.assertFalse(routes("helpers.ts", "const cache = new Map(); cache.get('/records')"))
        self.assertFalse(routes("server.js", "import 'express'; cache.get('/records', missing);"))
        self.assertFalse(routes("server.js", "import 'express'; app.get('/' + id, handler);"))
        self.assertFalse(routes("Program.cs", 'app.MapPost("/items/" + name, Buy)'))
        self.assertFalse(routes("routes.go", 'r.GET("/items/" + name, buy)'))
        self.assertFalse(routes("lib.ts", "'use server'; export async function saveAction() {}"))

    def test_js_backend_routes(self):
        for code, method, path in [
            ("import express from 'express';\napp.get('/v1/:id', get)", "GET", "/v1/{id}"),
            ("const srv = require('fastify');\nfastify.post('/buy', action)", "POST", "/buy"),
            ("import Router from '@koa/router';\nrouter.put('/cart', update)", "PUT", "/cart"),
            ("import '@nestjs/common'; @Controller('products')\n@Delete(':sku')", "DELETE", "/products/{sku}"),
            ("import http from 'node:http';\nif (req.url === '/live' && req.method === 'GET') {}", "GET", "/live"),
        ]:
            with self.subTest(code=code):
                self.assertEqual(routes("server.ts", code), [dict(method=method, line=2, route=path)])

    def test_python_decorators_do_not_execute(self):
        code = ("from fastapi import APIRouter\nr=APIRouter(prefix='/v2')\n"
                "@r.get('/item/{id}')\nasync def item(): pass\nraise RuntimeError('nunca executar')")
        self.assertEqual(routes("router.py", code), [dict(method="GET", route="/v2/item/{id}", line=3)])
        code = ("from flask import Blueprint\nbp=Blueprint('shop',__name__,url_prefix='/shop')\n"
                "@bp.route('/<int:id>', methods=['POST','GET'])\ndef item(id): pass")
        self.assertEqual(routes("controller.py", code),
                         [dict(method=m, route="/shop/{id}", line=3) for m in ("GET", "POST")])

    def test_backend_and_frontend_templates(self):
        for path, code, method, endpoint in [
            ("src/routes/product/[id]/+page.svelte", "<h1></h1>", "VIEW", "/product/{id}"),
            ("src/routes/pay/+server.ts", "export const POST = submit", "POST", "/pay"),
            ("app/pages/items/[id].vue", "<template />", "VIEW", "/items/{id}"),
            ("lib/router.dart", "GoRoute(path: '/area/:id', builder: x)", "VIEW", "/area/{id}"),
            ("src/app.routes.ts", "import '@angular/router'; ({path:'items', component:List})", "VIEW", "/items"),
            ("src/ui.tsx", "import 'react-router-dom'; <Route path='/pay' element={x}/>", "VIEW", "/pay"),
            ("routes.go", 'http.HandleFunc("GET /health", live)', "GET", "/health"),
            ("routes.go", 'router.POST("/buy/:id", buy)', "POST", "/buy/{id}"),
            ("Program.cs", 'app.MapPost("/ping", Ping);', "POST", "/ping"),
            ("Server.cs", '[Route("api/health")] [HttpGet("{id:int}")]', "GET", "/api/health/{id}"),
            ("Shop.java", '@RequestMapping("/shop") @PostMapping(path = "/buy")', "POST", "/shop/buy"),
            ("main.rs", 'use axum::Router; Router::new().route("/live", get(live))', "GET", "/live"),
            ("api.php", "Route::patch('/p/{id}', Controller::class);", "PATCH", "/p/{id}"),
        ]:
            with self.subTest(path=path):
                self.assertEqual(routes(path, code), [dict(method=method, line=1, route=endpoint)])
