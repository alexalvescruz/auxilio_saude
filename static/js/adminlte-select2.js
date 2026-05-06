window.SGPSelect2 = (function () {
    var SELECTOR = "select:not(.js-no-select2)";
    var openFocusHandlerBound = false;

    function buildConfig(element) {
        var config = {
            theme: "bootstrap4",
            language: "pt-BR",
            width: element.dataset.select2Width || "resolve",
            minimumResultsForSearch: 0,
        };

        if (element.dataset.select2Placeholder) {
            config.placeholder = element.dataset.select2Placeholder;
            config.allowClear = true;
        }

        if (element.hasAttribute("multiple")) {
            config.closeOnSelect = false;
        }

        return config;
    }

    function bind(rootElement) {
        var root = rootElement || document;
        if (!window.jQuery || !window.jQuery.fn || !window.jQuery.fn.select2) {
            return;
        }

        if (!openFocusHandlerBound) {
            window.jQuery(document).on("select2:open", function () {
                window.setTimeout(function () {
                    var openSearchField = document.querySelector(".select2-container--open .select2-search__field");
                    if (openSearchField) {
                        openSearchField.focus();
                    }
                }, 0);
            });
            openFocusHandlerBound = true;
        }

        root.querySelectorAll(SELECTOR).forEach(function (element) {
            if (element.dataset.select2Bound === "true") {
                return;
            }

            window.jQuery(element).select2(buildConfig(element));
            element.dataset.select2Bound = "true";
        });
    }

    return {
        bind: bind,
    };
})();
