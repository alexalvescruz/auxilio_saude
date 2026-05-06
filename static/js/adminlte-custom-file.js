window.SGPCustomFileInput = (function () {
    function getFileName(input) {
        if (input.files && input.files.length > 0) {
            return input.files[0].name;
        }
        if (!input.value) {
            return "";
        }
        return input.value.split("\\").pop();
    }

    function bind(rootElement) {
        var root = rootElement || document;
        var inputs = root.querySelectorAll(".custom-file-input");

        inputs.forEach(function (input) {
            if (input.dataset.sgpBound === "true") {
                return;
            }
            input.dataset.sgpBound = "true";

            var customFile = input.closest(".custom-file");
            var label = customFile ? customFile.querySelector(".custom-file-label") : null;
            if (label && !label.dataset.defaultText) {
                label.dataset.defaultText = label.textContent.trim() || "Selecionar arquivo";
            }

            input.addEventListener("change", function () {
                if (!label) {
                    return;
                }
                var fileName = getFileName(input);
                label.textContent = fileName || label.dataset.defaultText || "Selecionar arquivo";
            });
        });
    }

    return {
        bind: bind,
    };
})();
