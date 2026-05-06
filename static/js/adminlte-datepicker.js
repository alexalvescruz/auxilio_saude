window.SGPDatePicker = (function () {
    var SELECTOR = ".js-adminlte-datepicker, input[type='date']:not(.js-no-datepicker)";
    var TOOLTIPS_PT_BR = {
        today: "Ir para hoje",
        clear: "Limpar seleção",
        close: "Fechar",
        selectMonth: "Selecionar mês",
        prevMonth: "Mês anterior",
        nextMonth: "Próximo mês",
        selectYear: "Selecionar ano",
        prevYear: "Ano anterior",
        nextYear: "Próximo ano",
        selectDecade: "Selecionar década",
        prevDecade: "Década anterior",
        nextDecade: "Próxima década",
        prevCentury: "Século anterior",
        nextCentury: "Próximo século",
        pickHour: "Selecionar hora",
        incrementHour: "Incrementar hora",
        decrementHour: "Decrementar hora",
        pickMinute: "Selecionar minuto",
        incrementMinute: "Incrementar minuto",
        decrementMinute: "Decrementar minuto",
        pickSecond: "Selecionar segundo",
        incrementSecond: "Incrementar segundo",
        decrementSecond: "Decrementar segundo",
        togglePeriod: "Alternar período",
        selectTime: "Selecionar horário",
        selectDate: "Selecionar data",
    };

    function bind(rootElement) {
        if (!window.jQuery || !window.jQuery.fn || !window.jQuery.fn.datetimepicker) {
            return;
        }

        if (window.moment) {
            window.moment.locale("pt-br");
        }

        var root = rootElement || document;
        root.querySelectorAll(SELECTOR).forEach(function (input) {
            if (input.dataset.datepickerBound === "true") {
                return;
            }

            if (input.type === "date") {
                if (window.moment && input.value) {
                    var parsedValue = window.moment(input.value, "YYYY-MM-DD", true);
                    if (parsedValue.isValid()) {
                        input.value = parsedValue.format("DD/MM/YYYY");
                    }
                }
                input.setAttribute("type", "text");
            }

            input.classList.add("js-adminlte-datepicker", "datetimepicker-input");
            if (!input.getAttribute("placeholder")) {
                input.setAttribute("placeholder", "dd/mm/aaaa");
            }
            input.setAttribute("autocomplete", "off");
            var verticalPosition = (input.getAttribute("data-datepicker-vertical") || "auto").toLowerCase();
            var horizontalPosition = (input.getAttribute("data-datepicker-horizontal") || "auto").toLowerCase();

            window.jQuery(input).datetimepicker({
                format: "L",
                locale: "pt-br",
                useCurrent: false,
                allowInputToggle: true,
                widgetPositioning: {
                    vertical: verticalPosition,
                    horizontal: horizontalPosition,
                },
                buttons: {
                    showToday: true,
                    showClear: true,
                    showClose: true,
                },
                tooltips: TOOLTIPS_PT_BR,
                icons: {
                    time: "far fa-clock",
                    date: "far fa-calendar-alt",
                    up: "fas fa-chevron-up",
                    down: "fas fa-chevron-down",
                    previous: "fas fa-chevron-left",
                    next: "fas fa-chevron-right",
                    today: "far fa-calendar-check",
                    clear: "fas fa-trash",
                    close: "fas fa-times",
                },
            });

            input.dataset.datepickerBound = "true";
        });
    }

    return {
        bind: bind,
    };
})();
