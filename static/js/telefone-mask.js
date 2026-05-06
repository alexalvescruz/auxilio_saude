"use strict";

(function () {
    function digits(value) {
        return (value || "").replace(/\D/g, "").slice(0, 11);
    }

    function formatPhone(value) {
        var onlyDigits = digits(value);
        if (onlyDigits.length <= 2) {
            return onlyDigits ? "(" + onlyDigits : "";
        }
        if (onlyDigits.length <= 6) {
            return "(" + onlyDigits.slice(0, 2) + ") " + onlyDigits.slice(2);
        }
        if (onlyDigits.length <= 10) {
            return (
                "(" +
                onlyDigits.slice(0, 2) +
                ") " +
                onlyDigits.slice(2, 6) +
                "-" +
                onlyDigits.slice(6)
            );
        }
        return (
            "(" +
            onlyDigits.slice(0, 2) +
            ") " +
            onlyDigits.slice(2, 7) +
            "-" +
            onlyDigits.slice(7)
        );
    }

    function bindPhoneMask() {
        var inputs = document.querySelectorAll(".js-telefone-mask");
        inputs.forEach(function (input) {
            input.addEventListener("input", function () {
                input.value = formatPhone(input.value);
            });
            input.value = formatPhone(input.value);
        });
    }

    window.SGPTelefoneMask = {
        bind: bindPhoneMask,
        format: formatPhone,
    };
})();

