"use strict";

(function () {
    function normalizeLabel(value) {
        return (value || "")
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "")
            .toLowerCase()
            .trim();
    }

    function resolveBreadcrumbUrl(label, previousLabel, config) {
        var normalized = normalizeLabel(label);
        var previous = normalizeLabel(previousLabel);

        if (normalized === "acesso" || normalized === "governanca de acesso") {
            return config.acessoHomeUrl || "";
        }
        if (normalized === "grupos") {
            return config.acessoGroupsUrl || "";
        }
        if (previous === "grupos" && config.groupDetailUrl) {
            return config.groupDetailUrl || "";
        }
        if (normalized === "usuarios") {
            if (previous === "acesso") {
                return config.acessoUsersUrl || "";
            }
            return config.usuariosUrl || "";
        }
        if (normalized === "estrutura") {
            return config.estruturaUrl || config.homeUrl || "";
        }
        if (normalized === "unidades" || normalized === "unidades administrativas") {
            return config.unidadesUrl || "";
        }
        if (normalized === "cargos") {
            return config.cargosUrl || "";
        }
        if (normalized === "cadastro") {
            return config.cadastroUrl || config.homeUrl || "";
        }
        if (normalized === "perfil" || normalized === "meu perfil") {
            if (normalized === "perfil") {
                return config.perfilUrl || config.homeUrl || "";
            }
            return config.meuPerfilUrl || "";
        }
        if (normalized === "auditoria" || normalized === "auditoria corporativa") {
            return config.auditoriaUrl || "";
        }

        return "";
    }

    function buildItem(label, url, active) {
        return {
            label: label,
            url: url || "",
            active: !!active,
        };
    }

    function normalizeDisplayLabel(label) {
        var normalized = normalizeLabel(label);
        if (normalized === "unidades administrativas") {
            return "Unidades";
        }
        return label;
    }

    function removeRedundantSegments(segments) {
        var result = [];
        for (var i = 0; i < segments.length; i += 1) {
            var current = normalizeLabel(segments[i]);
            var next = i + 1 < segments.length ? normalizeLabel(segments[i + 1]) : "";

            // "Estrutura" não possui destino próprio; mantém apenas o item específico seguinte.
            if (
                current === "estrutura" &&
                (next === "unidades" || next === "unidades administrativas" || next === "cargos")
            ) {
                continue;
            }

            result.push(segments[i]);
        }
        return result;
    }

    function init() {
        var breadcrumb = document.querySelector(".content-header ol.breadcrumb");
        if (!breadcrumb) {
            return;
        }

        var activeItem = breadcrumb.querySelector("li.breadcrumb-item.active:last-child");
        if (!activeItem) {
            return;
        }

        var rawText = (activeItem.textContent || "").trim();
        if (!rawText || rawText.indexOf("/") === -1) {
            return;
        }

        var config = window.SGPBreadcrumbsConfig || {};
        var currentHomeLink = breadcrumb.querySelector("li.breadcrumb-item a");
        var homeLabel = currentHomeLink ? (currentHomeLink.textContent || "Início").trim() : "Início";
        var homeUrl = currentHomeLink ? (currentHomeLink.getAttribute("href") || "") : (config.homeUrl || "/");

        var segments = rawText
            .split("/")
            .map(function (segment) {
                return segment.trim();
            })
            .filter(function (segment) {
                return segment.length > 0;
            });

        if (!segments.length) {
            return;
        }

        if (normalizeLabel(segments[0]) === "inicio") {
            segments.shift();
        }

        segments = removeRedundantSegments(segments);

        if (!segments.length) {
            return;
        }

        var items = [buildItem(homeLabel || "Início", homeUrl || config.homeUrl || "/", false)];
        for (var i = 0; i < segments.length; i += 1) {
            var label = segments[i];
            var isLast = i === segments.length - 1;
            var previousLabel = i > 0 ? segments[i - 1] : "";
            var url = isLast ? "" : resolveBreadcrumbUrl(label, previousLabel, config);
            items.push(buildItem(normalizeDisplayLabel(label), url, isLast));
        }

        breadcrumb.innerHTML = "";
        items.forEach(function (item) {
            var li = document.createElement("li");
            li.className = "breadcrumb-item" + (item.active ? " active" : "");

            if (item.url && !item.active) {
                var link = document.createElement("a");
                link.href = item.url;
                link.textContent = item.label;
                li.appendChild(link);
            } else {
                li.textContent = item.label;
            }

            breadcrumb.appendChild(li);
        });
    }

    window.SGPBreadcrumbs = {
        init: init,
    };
})();
