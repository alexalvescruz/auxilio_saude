"use strict";

(function () {
    var STORAGE_KEY = "sgp_theme";
    var THEME_DARK = "dark";
    var THEME_LIGHT = "light";

    function getStoredTheme() {
        try {
            var stored = localStorage.getItem(STORAGE_KEY);
            if (stored === THEME_DARK || stored === THEME_LIGHT) {
                return stored;
            }
        } catch (error) {
            return null;
        }
        return null;
    }

    function getPreferredTheme() {
        return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
            ? THEME_DARK
            : THEME_LIGHT;
    }

    function resolveTheme() {
        return getStoredTheme() || getPreferredTheme();
    }

    function persistTheme(theme) {
        try {
            localStorage.setItem(STORAGE_KEY, theme);
        } catch (error) {
            // Ignore browser storage restrictions.
        }
    }

    function updateThemeControls(theme) {
        var isDark = theme === THEME_DARK;
        var toggles = document.querySelectorAll("[data-theme-toggle]");
        toggles.forEach(function (toggle) {
            toggle.setAttribute("aria-label", isDark ? "Ativar modo claro" : "Ativar modo escuro");
            toggle.setAttribute("title", isDark ? "Modo claro" : "Modo escuro");
            toggle.setAttribute("aria-pressed", String(isDark));

            var icon = toggle.querySelector("i");
            if (icon) {
                icon.classList.remove("fa-moon", "fa-sun", "fas", "far");
                if (isDark) {
                    // "sun" em FA5 funciona melhor com estilo regular.
                    icon.classList.add("far", "fa-sun");
                } else {
                    icon.classList.add("fas", "fa-moon");
                }
            }
        });

        var switches = document.querySelectorAll("[data-theme-toggle-switch]");
        switches.forEach(function (switchControl) {
            switchControl.checked = isDark;
            switchControl.setAttribute("aria-checked", String(isDark));
        });

        var labels = document.querySelectorAll("[data-theme-state-label]");
        labels.forEach(function (label) {
            label.textContent = isDark ? "Escuro" : "Claro";
        });
    }

    function applyTheme(theme) {
        var body = document.body;
        if (!body) {
            return;
        }
        var isDark = theme === THEME_DARK;
        body.classList.toggle("dark-mode", isDark);
        body.setAttribute("data-theme", isDark ? THEME_DARK : THEME_LIGHT);
        document.documentElement.setAttribute("data-theme", isDark ? THEME_DARK : THEME_LIGHT);
        updateThemeControls(isDark ? THEME_DARK : THEME_LIGHT);
    }

    function toggleTheme() {
        var currentTheme = document.body.classList.contains("dark-mode") ? THEME_DARK : THEME_LIGHT;
        var nextTheme = currentTheme === THEME_DARK ? THEME_LIGHT : THEME_DARK;
        persistTheme(nextTheme);
        applyTheme(nextTheme);
    }

    function bindHandlers() {
        var toggles = document.querySelectorAll("[data-theme-toggle]");
        toggles.forEach(function (toggle) {
            toggle.addEventListener("click", function (event) {
                event.preventDefault();
                toggleTheme();
            });
        });

        var switches = document.querySelectorAll("[data-theme-toggle-switch]");
        switches.forEach(function (switchControl) {
            switchControl.addEventListener("change", function () {
                var selectedTheme = switchControl.checked ? THEME_DARK : THEME_LIGHT;
                persistTheme(selectedTheme);
                applyTheme(selectedTheme);
            });
        });
    }

    function init() {
        applyTheme(resolveTheme());
        bindHandlers();
    }

    window.SGPThemeToggle = {
        init: init,
        applyTheme: applyTheme,
        resolveTheme: resolveTheme,
    };
})();
