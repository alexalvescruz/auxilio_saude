(function (window, document) {
    "use strict";

    if (!window || !document) {
        return;
    }

    var idCounter = 0;

    function nextId(prefix) {
        idCounter += 1;
        return prefix + "-" + idCounter;
    }

    function updateCardCollapseState(trigger) {
        if (!trigger) return;
        var card = trigger.closest(".card");
        if (!card) return;
        var expanded = !card.classList.contains("collapsed-card");
        trigger.setAttribute("aria-expanded", expanded ? "true" : "false");
    }

    function bindCardCollapseAria() {
        var triggers = document.querySelectorAll("[data-card-widget='collapse']");
        triggers.forEach(function (trigger) {
            var card = trigger.closest(".card");
            if (!card) return;

            if (!card.id) {
                card.id = nextId("sgp-card");
            }

            trigger.setAttribute("aria-controls", card.id);
            if (!trigger.hasAttribute("aria-expanded")) {
                updateCardCollapseState(trigger);
            }

            if (!trigger.getAttribute("aria-label")) {
                var title = trigger.getAttribute("title");
                if (title) {
                    trigger.setAttribute("aria-label", title);
                }
            }

            if (!window.jQuery) return;
            var $card = window.jQuery(card);
            $card.off("collapsed.lte.cardwidget.sgpui expanded.lte.cardwidget.sgpui");
            $card.on("collapsed.lte.cardwidget.sgpui expanded.lte.cardwidget.sgpui", function () {
                updateCardCollapseState(trigger);
            });
        });
    }

    function bindDropdownAria() {
        var dropdownTriggers = document.querySelectorAll("[data-toggle='dropdown']");
        dropdownTriggers.forEach(function (trigger) {
            if (!trigger.hasAttribute("aria-haspopup")) {
                trigger.setAttribute("aria-haspopup", "true");
            }
            if (!trigger.hasAttribute("aria-expanded")) {
                trigger.setAttribute("aria-expanded", "false");
            }
        });

        if (!window.jQuery) return;
        window.jQuery(document)
            .off("show.bs.dropdown.sgpui hide.bs.dropdown.sgpui")
            .on("show.bs.dropdown.sgpui", function (event) {
                var toggle = event.target && event.target.querySelector("[data-toggle='dropdown']");
                if (toggle) toggle.setAttribute("aria-expanded", "true");
            })
            .on("hide.bs.dropdown.sgpui", function (event) {
                var toggle = event.target && event.target.querySelector("[data-toggle='dropdown']");
                if (toggle) toggle.setAttribute("aria-expanded", "false");
            });
    }

    function bindIconButtonAriaLabel() {
        var elements = document.querySelectorAll("button, a.btn, a.nav-link[role='button']");
        elements.forEach(function (element) {
            if (element.hasAttribute("aria-label")) return;
            var text = (element.textContent || "").replace(/\s+/g, " ").trim();
            if (text) return;
            var icon = element.querySelector("i, svg");
            if (!icon) return;

            var title = element.getAttribute("title");
            if (title && title.trim()) {
                element.setAttribute("aria-label", title.trim());
            }
        });
    }

    function updateTableOverflowState() {
        var wrappers = document.querySelectorAll(".table-responsive");
        wrappers.forEach(function (wrapper) {
            var isOverflowing = wrapper.scrollWidth > wrapper.clientWidth + 2;
            wrapper.setAttribute("data-overflowing", isOverflowing ? "true" : "false");
        });
    }

    function bindTableOverflowObserver() {
        updateTableOverflowState();
        window.addEventListener("resize", updateTableOverflowState, { passive: true });
        window.setTimeout(updateTableOverflowState, 120);
    }

    function bindSkipLinkFocus() {
        var skipLink = document.querySelector(".sgp-skip-link");
        var mainContent = document.getElementById("main-content");
        if (!skipLink || !mainContent) return;
        skipLink.addEventListener("click", function () {
            window.setTimeout(function () {
                mainContent.focus();
            }, 0);
        });
    }

    function parseAutoDismissSeconds(rawValue) {
        var seconds = parseInt(rawValue, 10);
        if (isNaN(seconds) || seconds < 1) {
            return null;
        }
        return seconds;
    }

    function closeAlertElement(alert) {
        if (!alert || !alert.parentNode) return;

        if (window.jQuery && window.jQuery.fn && window.jQuery.fn.alert) {
            window.jQuery(alert).alert("close");
            return;
        }

        var closeButton = alert.querySelector("[data-dismiss='alert'], .close");
        if (closeButton) {
            closeButton.click();
            return;
        }

        alert.parentNode.removeChild(alert);
    }

    function ensureAutoDismissProgressBar(alert, seconds) {
        if (!alert || !seconds) return;

        var bar = alert.querySelector(".sgp-alert-autoclose-bar");
        if (!bar) {
            bar = document.createElement("span");
            bar.className = "sgp-alert-autoclose-bar";
            bar.setAttribute("aria-hidden", "true");
            alert.appendChild(bar);
        }

        bar.style.animationDuration = seconds + "s";
    }

    function bindAutoDismissAlerts(root) {
        var scope = root && root.querySelectorAll ? root : document;
        var alerts = scope.querySelectorAll(".alert.alert-dismissible[data-auto-dismiss-seconds]");

        alerts.forEach(function (alert) {
            if (alert.getAttribute("data-auto-dismiss-bound") === "true") {
                return;
            }

            var seconds = parseAutoDismissSeconds(alert.getAttribute("data-auto-dismiss-seconds"));
            if (seconds === null) {
                return;
            }

            alert.setAttribute("data-auto-dismiss-bound", "true");
            ensureAutoDismissProgressBar(alert, seconds);

            var timeoutId = window.setTimeout(function () {
                closeAlertElement(alert);
            }, seconds * 1000);

            if (window.jQuery) {
                window.jQuery(alert).one("closed.bs.alert", function () {
                    window.clearTimeout(timeoutId);
                });
            }
        });
    }

    function isTooltipAvailable() {
        return Boolean(window.jQuery && window.jQuery.fn && window.jQuery.fn.tooltip);
    }

    function shouldBindTooltip(element) {
        if (!element || typeof element.getAttribute !== "function") return false;
        if (["OPTION", "LINK", "META", "SCRIPT", "STYLE", "TITLE"].indexOf(element.tagName) >= 0) return false;
        if (element.hasAttribute("data-tooltip-native")) return false;
        if (element.getAttribute("data-toggle") === "popover") return false;
        if (element.getAttribute("data-bs-toggle") === "popover") return false;
        if (element.classList && element.classList.contains("select2-selection__rendered")) return false;
        var title = (element.getAttribute("title") || "").trim();
        var originalTitle = (element.getAttribute("data-original-title") || "").trim();
        return Boolean(title || originalTitle);
    }

    function ensureTooltipAttribute(element) {
        if (!element || typeof element.setAttribute !== "function") return;
        var hasToggle = element.hasAttribute("data-toggle") || element.hasAttribute("data-bs-toggle");
        if (!hasToggle) {
            element.setAttribute("data-toggle", "tooltip");
        }
    }

    function getTooltipTargets(root) {
        var scope = root && root.querySelectorAll ? root : document;
        var nodes = scope.querySelectorAll("[data-toggle='tooltip'], [data-bs-toggle='tooltip'], [title]");
        var targets = [];

        if (scope !== document && scope.nodeType === 1) {
            var isRootTooltipCandidate =
                (scope.matches && scope.matches("[data-toggle='tooltip'], [data-bs-toggle='tooltip'], [title]")) ||
                Boolean(scope.getAttribute && scope.getAttribute("data-original-title"));
            if (isRootTooltipCandidate && shouldBindTooltip(scope)) {
                ensureTooltipAttribute(scope);
                targets.push(scope);
            }
        }

        nodes.forEach(function (node) {
            if (!shouldBindTooltip(node)) return;
            ensureTooltipAttribute(node);
            targets.push(node);
        });
        return targets;
    }

    function refreshTooltips(root) {
        if (!isTooltipAvailable()) return;
        var targets = getTooltipTargets(root);
        targets.forEach(function (target) {
            var $target = window.jQuery(target);
            if (!$target.data("bs.tooltip")) {
                $target.tooltip({
                    container: "body",
                    boundary: "window",
                });
            }
        });
    }

    function hideTooltipInstance(element) {
        if (!isTooltipAvailable() || !element) return;
        var $element = window.jQuery(element);
        if ($element.data("bs.tooltip")) {
            $element.tooltip("hide");
        }
    }

    function hideTooltipsInScope(root) {
        if (!isTooltipAvailable()) return;
        var scope = root && root.querySelectorAll ? root : document;
        var targets = scope.querySelectorAll("[data-toggle='tooltip'], [data-bs-toggle='tooltip']");
        targets.forEach(function (target) {
            hideTooltipInstance(target);
        });
    }

    function bindTooltipLifecycle() {
        if (!isTooltipAvailable()) return;
        refreshTooltips(document);

        var refreshFromEvent = function (event) {
            refreshTooltips((event && event.target) || document);
        };

        window.jQuery(document)
            .off("shown.bs.modal.sgpui shown.bs.dropdown.sgpui shown.bs.tab.sgpui")
            .on("shown.bs.modal.sgpui shown.bs.dropdown.sgpui shown.bs.tab.sgpui", refreshFromEvent);

        window.jQuery(document)
            .off("mousedown.sgpuiTooltip click.sgpuiTooltip keydown.sgpuiTooltip")
            .on("mousedown.sgpuiTooltip click.sgpuiTooltip", "[data-toggle='tooltip'], [data-bs-toggle='tooltip']", function () {
                hideTooltipInstance(this);
            })
            .on("keydown.sgpuiTooltip", "[data-toggle='tooltip'], [data-bs-toggle='tooltip']", function (event) {
                if (event.key === "Enter" || event.key === " ") {
                    hideTooltipInstance(this);
                }
            });

        window.jQuery(document)
            .off("hide.bs.modal.sgpuiTooltip hide.bs.dropdown.sgpuiTooltip")
            .on("hide.bs.modal.sgpuiTooltip hide.bs.dropdown.sgpuiTooltip", function (event) {
                hideTooltipsInScope((event && event.target) || document);
            });
    }

    function init() {
        bindCardCollapseAria();
        bindDropdownAria();
        bindIconButtonAriaLabel();
        bindTableOverflowObserver();
        bindSkipLinkFocus();
        bindAutoDismissAlerts(document);
        bindTooltipLifecycle();
    }

    window.SGPUIStandards = {
        init: init,
        refreshTooltips: refreshTooltips,
        bindAutoDismissAlerts: bindAutoDismissAlerts,
    };

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})(window, document);
