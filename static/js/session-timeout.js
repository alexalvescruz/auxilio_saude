window.SGPSessionTimeout = (function () {
    var intervalId = null;
    var remainingSeconds = 0;
    var timerElement = null;
    var valueElement = null;
    var loginUrl = "";
    var timedOut = false;

    function formatDuration(totalSeconds) {
        var safeSeconds = Math.max(0, totalSeconds);
        var minutes = Math.floor(safeSeconds / 60);
        var seconds = safeSeconds % 60;
        return String(minutes).padStart(2, "0") + ":" + String(seconds).padStart(2, "0");
    }

    function applyStateClass() {
        if (!timerElement) return;
        timerElement.classList.remove("is-warning", "is-danger");

        if (remainingSeconds <= 60) {
            timerElement.classList.add("is-danger");
        } else if (remainingSeconds <= 300) {
            timerElement.classList.add("is-warning");
        }
    }

    function updateView() {
        if (!valueElement) return;
        valueElement.textContent = formatDuration(remainingSeconds);
        applyStateClass();
    }

    function onTimeoutReached() {
        if (timedOut) return;
        timedOut = true;
        if (intervalId) {
            window.clearInterval(intervalId);
            intervalId = null;
        }
        if (loginUrl) {
            window.location.href = loginUrl;
        }
    }

    function tick() {
        remainingSeconds -= 1;
        if (remainingSeconds <= 0) {
            remainingSeconds = 0;
            updateView();
            onTimeoutReached();
            return;
        }
        updateView();
    }

    function toggleExpanded() {
        if (!timerElement) return;
        var isCollapsed = timerElement.classList.contains("is-collapsed");
        if (isCollapsed) {
            timerElement.classList.remove("is-collapsed");
            timerElement.setAttribute("aria-expanded", "true");
            return;
        }
        timerElement.classList.add("is-collapsed");
        timerElement.setAttribute("aria-expanded", "false");
    }

    function bind() {
        timerElement = document.getElementById("sessionTimeoutTimer");
        if (!timerElement) return;

        valueElement = timerElement.querySelector(".session-timeout-value");
        if (!valueElement) return;

        remainingSeconds = parseInt(timerElement.dataset.timeoutSeconds || "0", 10);
        if (!remainingSeconds || Number.isNaN(remainingSeconds) || remainingSeconds <= 0) {
            valueElement.textContent = "--:--";
            return;
        }

        loginUrl = timerElement.dataset.loginUrl || "";
        updateView();
        intervalId = window.setInterval(tick, 1000);

        timerElement.addEventListener("click", function () {
            toggleExpanded();
        });

        timerElement.addEventListener("keydown", function (event) {
            if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                toggleExpanded();
            }
        });
    }

    return {
        bind: bind,
    };
})();
