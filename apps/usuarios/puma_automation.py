from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from django.conf import settings
from django.utils import timezone


def _load_playwright_sync_api():
    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Playwright não está instalado no ambiente. "
            "Instale a dependência e execute `playwright install chromium`."
        ) from exc
    return PlaywrightTimeoutError, sync_playwright


def ensure_playwright_ready() -> None:
    _load_playwright_sync_api()


@dataclass(slots=True)
class ProjetoPumaDownloadResult:
    filename: str
    content: bytes
    sha256: str
    referencia_data: Any
    local: str
    grau_ua: str
    atividade_ua: str
    metadados: dict[str, Any] | None = None


class ProjetoPumaAutomationError(RuntimeError):
    def __init__(self, message: str, *, metadados: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.metadados = metadados or {}


def _normalize_text(value: Any) -> str:
    return str(value or "").strip()


def _normalize_choice(value: Any) -> str:
    return _normalize_text(value).casefold()


def _first_non_empty(*values: str) -> str:
    for value in values:
        normalized = _normalize_text(value)
        if normalized:
            return normalized
    return ""


class ProjetoPumaPlaywrightService:
    def __init__(
        self,
        *,
        logger: Callable[[str], None] | None = None,
        headless_override: bool | None = None,
        keep_open_on_error_seconds: int = 0,
    ) -> None:
        self.logger = logger
        self.base_url = _normalize_text(
            getattr(
                settings,
                "USUARIOS_PUMA_URL",
                "https://www.tjsp.jus.br/RHF/Relatorios/RelatoriosWeb/Resolucao76CNJ/RelatorioNomProjetoPuma.aspx",
            )
        )
        self.username = _normalize_text(getattr(settings, "USUARIOS_PUMA_USERNAME", ""))
        self.password = _normalize_text(getattr(settings, "USUARIOS_PUMA_PASSWORD", ""))
        self.timeout_ms = int(getattr(settings, "USUARIOS_PUMA_TIMEOUT_MS", 60000) or 60000)
        self.headless = (
            bool(headless_override)
            if headless_override is not None
            else bool(getattr(settings, "USUARIOS_PUMA_HEADLESS", True))
        )
        self.keep_open_on_error_seconds = max(int(keep_open_on_error_seconds or 0), 0)
        self.login_username_selector = _normalize_text(
            getattr(
                settings,
                "USUARIOS_PUMA_LOGIN_USERNAME_SELECTOR",
                "input[name='txtLogin'], input[id*='txtLogin'], input[name*='Login'], input[id*='Login'], input[type='text']",
            )
        )
        self.login_password_selector = _normalize_text(
            getattr(
                settings,
                "USUARIOS_PUMA_LOGIN_PASSWORD_SELECTOR",
                "input[name='txtSenha'], input[id*='Senha'], input[name*='Senha'], input[type='password']",
            )
        )
        self.login_submit_selector = _normalize_text(
            getattr(
                settings,
                "USUARIOS_PUMA_LOGIN_SUBMIT_SELECTOR",
                "button:has-text('Entrar'), input[type='submit'][value*='Entrar'], input[type='button'][value*='Entrar'], button[type='submit']",
            )
        )
        self.referencia_selector = _normalize_text(
            getattr(
                settings,
                "USUARIOS_PUMA_DATA_REFERENCIA_SELECTOR",
                "input[name='ctl00$ContentPlaceHolder1$ctlDataReferencia$txtData'], "
                "input[id='ctl00_ContentPlaceHolder1_ctlDataReferencia_txtData'], "
                "input[name='txtDataReferencia'], input[id*='DataReferencia'], input[name*='DataReferencia'], "
                "input[id*='DataRef'], input[name*='DataRef']",
            )
        )
        self.local_selector = _normalize_text(
            getattr(
                settings,
                "USUARIOS_PUMA_LOCAL_SELECTOR",
                "select[name='ctl00$ContentPlaceHolder1$ctlTipoLocal$ddlItem'], "
                "select[id='ctl00_ContentPlaceHolder1_ctlTipoLocal_ddlItem'], "
                "select[name='ddlLocal'], select[id*='ddlLocal'], select[name*='TipoLocal'], "
                "select[id*='TipoLocal'], select[name*='Local'], select[id*='Local']",
            )
        )
        self.grau_ua_selector = _normalize_text(
            getattr(
                settings,
                "USUARIOS_PUMA_GRAU_UA_SELECTOR",
                "select[name='ctl00$ContentPlaceHolder1$ctlGrauUA$ddlItem'], "
                "select[id='ctl00_ContentPlaceHolder1_ctlGrauUA_ddlItem'], "
                "select[name*='ddlGrauUA'], select[id*='ddlGrauUA'], "
                "select[name*='GrauUA'], select[id*='GrauUA']",
            )
        )
        self.atividade_ua_selector = _normalize_text(
            getattr(
                settings,
                "USUARIOS_PUMA_ATIVIDADE_UA_SELECTOR",
                "select[name='ctl00$ContentPlaceHolder1$ctlAtividadeUA$ddlItem'], "
                "select[id='ctl00_ContentPlaceHolder1_ctlAtividadeUA_ddlItem'], "
                "select[name='ddlAtividadeUA'], select[id*='ddlAtividadeUA'], select[name*='AtividadeUA'], "
                "select[id*='AtividadeUA']",
            )
        )
        self.visualizar_selector = _normalize_text(
            getattr(
                settings,
                "USUARIOS_PUMA_VISUALIZAR_SELECTOR",
                "input[name='ctl00$ContentPlaceHolder1$btnVisualizar'], "
                "input[id='ctl00_ContentPlaceHolder1_btnVisualizar'], "
                "input[type='image'][title*='Visualizar'], input[type='submit'][value*='Visualizar'], "
                "input[id*='Visualizar'], "
                "button:has-text('Visualizar'), a:has-text('Visualizar')",
            )
        )
        self.export_excel_selector = _normalize_text(
            getattr(
                settings,
                "USUARIOS_PUMA_EXPORT_EXCEL_SELECTOR",
                "input[type='image'][title*='Excel'], input[id*='ItnExcel'], input[name*='ItnExcel'], input[src*='excel']",
            )
        )
        self.action_button_label = "Visualizar"

    def _log(self, message: str) -> None:
        if self.logger is not None:
            self.logger(message)

    def baixar_relatorio_excel(self, *, referencia=None) -> ProjetoPumaDownloadResult:
        PlaywrightTimeoutError, sync_playwright = _load_playwright_sync_api()
        ensure_playwright_ready()
        if not bool(getattr(settings, "USUARIOS_PUMA_AUTOMATION_ENABLED", False)):
            raise RuntimeError("USUARIOS_PUMA_AUTOMATION_ENABLED está desativado.")
        if not self.base_url:
            raise RuntimeError("USUARIOS_PUMA_URL não configurado.")

        reference = referencia or timezone.localdate()
        metadados: dict[str, Any] = {"base_url": self.base_url, "headless": self.headless}
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=self.headless)
            context = browser.new_context(ignore_https_errors=True, accept_downloads=True)
            page = context.new_page()
            page.set_default_timeout(self.timeout_ms)
            try:
                self._log("Abrindo o Portal de Relatórios do Projeto Puma.")
                page.goto(self.base_url, wait_until="domcontentloaded")
                self._ensure_authenticated(page)
                self._ensure_form_ready(page)
                filtros_aplicados = self._ensure_required_filters(page, reference=reference)
                referencia_aplicada = filtros_aplicados["referencia_data"]
                local = filtros_aplicados["local"]
                grau_ua = filtros_aplicados["grau_ua"]
                atividade_ua = filtros_aplicados["atividade_ua"]
                download = self._download_excel(page)
                metadados.update(
                    {
                        "url_final": page.url,
                        "referencia_data": referencia_aplicada.strftime("%Y-%m-%d"),
                        "local": local,
                        "grau_ua": grau_ua,
                        "atividade_ua": atividade_ua,
                        "download_filename": download["filename"],
                    }
                )
                return ProjetoPumaDownloadResult(
                    filename=download["filename"],
                    content=download["content"],
                    sha256=download["sha256"],
                    referencia_data=referencia_aplicada,
                    local=local,
                    grau_ua=grau_ua,
                    atividade_ua=atividade_ua,
                    metadados=metadados,
                )
            except PlaywrightTimeoutError as exc:
                self._pause_for_visual_inspection_on_error(page)
                raise ProjetoPumaAutomationError(
                    f"Timeout na automação do Projeto Puma: {exc}",
                    metadados=metadados,
                ) from exc
            except Exception as exc:
                self._pause_for_visual_inspection_on_error(page)
                if isinstance(exc, ProjetoPumaAutomationError):
                    raise
                raise ProjetoPumaAutomationError(str(exc), metadados=metadados) from exc
            finally:
                context.close()
                browser.close()

    def _pause_for_visual_inspection_on_error(self, page) -> None:
        if self.headless or self.keep_open_on_error_seconds <= 0:
            return
        self._log(
            "Falha detectada. Mantendo a janela do navegador aberta por "
            f"{self.keep_open_on_error_seconds} segundo(s) para inspeção visual."
        )
        try:
            page.bring_to_front()
        except Exception:
            pass
        try:
            page.wait_for_timeout(self.keep_open_on_error_seconds * 1000)
        except Exception:
            return

    def _get_authenticated_indicator_selector(self) -> str:
        return _first_non_empty(
            self.referencia_selector,
            self.local_selector,
            self.grau_ua_selector,
            self.atividade_ua_selector,
            self.visualizar_selector,
        )

    def _ensure_authenticated(self, page) -> None:
        authenticated_selector = self._get_authenticated_indicator_selector()
        if authenticated_selector and self._has_selector(page, authenticated_selector, timeout_ms=3000):
            self._log("Sessão do Portal Puma já autenticada.")
            return

        if not self._has_selector(page, self.login_username_selector, timeout_ms=5000):
            return

        if not self.username or not self.password:
            raise RuntimeError(
                "Credenciais do Portal Puma não configuradas. Defina USUARIOS_PUMA_USERNAME e USUARIOS_PUMA_PASSWORD."
            )

        self._log("Preenchendo login institucional no Portal Puma.")
        username_locator = page.locator(self.login_username_selector).first
        password_locator = page.locator(self.login_password_selector).first
        username_locator.fill(self.username)
        password_locator.fill(self.password)
        self._log("Enviando formulário de login do Portal Puma.")
        password_locator.press("Enter")
        if self._has_selector(page, self.login_username_selector, timeout_ms=3000):
            if not self._has_selector(page, self.login_submit_selector, timeout_ms=3000):
                raise RuntimeError(
                    "O formulário de login do Portal Puma não respondeu ao Enter e o botão Entrar não foi localizado."
                )
            page.locator(self.login_submit_selector).first.click()
        page.wait_for_load_state("domcontentloaded")
        page.wait_for_timeout(1000)
        if authenticated_selector and not self._has_selector(page, authenticated_selector, timeout_ms=3000):
            self._log("Sessão autenticada. Reabrindo a URL do relatório Projeto Puma.")
            page.goto(self.base_url, wait_until="domcontentloaded")
            page.wait_for_timeout(1000)

    def _has_selector(self, page, selector: str, *, timeout_ms: int) -> bool:
        if not selector:
            return False
        try:
            page.locator(selector).first.wait_for(state="attached", timeout=timeout_ms)
            return True
        except Exception:
            return False

    def _ensure_form_ready(self, page) -> None:
        self._wait_for_filter_controls(page)

    def _ensure_reference_date(self, page, *, reference) -> Any:
        formatted_reference = reference.strftime("%d/%m/%Y")
        locator = page.locator(self.referencia_selector).first
        locator.wait_for(state="attached")
        current_value = self._get_input_value(page, self.referencia_selector)
        if current_value == formatted_reference:
            self._log(f"Campo Data de referência já preenchido com {current_value}.")
            return self._parse_reference_date(current_value) or reference
        if current_value:
            self._log(
                "Campo Data de referência está com valor diferente do esperado "
                f"({current_value}). Corrigindo para {formatted_reference}."
            )
        self._log(f"Preenchendo Data de referência com {formatted_reference}.")
        for attempt in range(2):
            locator = page.locator(self.referencia_selector).first
            locator.fill(formatted_reference)
            locator.press("Tab")
            self._wait_after_filter_change(page)
            applied_value = self._get_input_value(page, self.referencia_selector)
            if applied_value == formatted_reference:
                return self._parse_reference_date(applied_value) or reference
            if attempt == 0:
                self._log(
                    "A Data de referência não foi persistida após o postback. "
                    "Tentando reaplicar o valor."
                )
        raise RuntimeError(
            "Não foi possível definir a Data de referência "
            f"como {formatted_reference}. Valor atual: {self._get_input_value(page, self.referencia_selector) or '--'}."
        )

    def _get_input_value(self, page, selector: str) -> str:
        return _normalize_text(page.eval_on_selector(selector, "el => el.value"))

    def _ensure_select_option(self, page, selector: str, *, desired_label: str) -> str:
        desired_key = _normalize_choice(desired_label)
        for attempt in range(2):
            locator = page.locator(selector).first
            locator.wait_for(state="attached")
            available = self._get_select_options(page, selector)
            selected_label = self._get_selected_label(page, selector)
            if _normalize_choice(selected_label) == desired_key:
                self._log(f"Filtro já configurado com a opção {desired_label}.")
                return selected_label
            matched_option: tuple[str, str] | None = None
            fallback_option: tuple[str, str] | None = None
            for option in available:
                option_label = _normalize_text(option.get("label"))
                option_value = _normalize_text(option.get("value"))
                normalized_label = _normalize_choice(option_label)
                normalized_value = _normalize_choice(option_value)
                if normalized_label == desired_key or normalized_value == desired_key:
                    matched_option = (option_label, option_value)
                    break
                if fallback_option is None and (desired_key in normalized_label or desired_key in normalized_value):
                    fallback_option = (option_label, option_value)
            option_match = matched_option or fallback_option
            if option_match is None:
                continue
            option_label, option_value = option_match
            self._log(f"Selecionando {desired_label}.")
            if option_value:
                locator.select_option(value=option_value)
            else:
                locator.select_option(label=option_label)
            self._wait_after_filter_change(page)
            applied_label = self._get_selected_label(page, selector)
            if _normalize_choice(applied_label) == desired_key:
                return applied_label or option_label or desired_label
            if attempt == 0:
                self._log(
                    f"O filtro {desired_label} não foi mantido após o postback. "
                    "Tentando reaplicar."
                )
        raise RuntimeError(f"A opção obrigatória '{desired_label}' não está disponível no seletor {selector}.")

    def _wait_after_filter_change(self, page) -> None:
        self._wait_for_postback_completion(page)
        self._wait_for_filter_controls(page)

    def _wait_for_postback_completion(self, page, *, idle_ms: int = 400) -> None:
        try:
            page.wait_for_load_state("domcontentloaded")
        except Exception:
            pass
        # O ASP.NET agenda o __doPostBack com setTimeout(0); aguarda a mudança
        # começar antes de observar a estabilização da tela.
        page.wait_for_timeout(200)
        try:
            page.wait_for_function(
                """
                ({ idleMs }) => {
                    const now = Date.now();
                    const getPageRequestManager = () => {
                        if (!(window.Sys && window.Sys.WebForms && window.Sys.WebForms.PageRequestManager)) {
                            return null;
                        }
                        try {
                            return window.Sys.WebForms.PageRequestManager.getInstance();
                        } catch (error) {
                            return null;
                        }
                    };
                    const requestManager = getPageRequestManager();
                    const stateKey = [
                        document.readyState,
                        requestManager && requestManager.get_isInAsyncPostBack && requestManager.get_isInAsyncPostBack()
                            ? "busy"
                            : "idle",
                    ].join("|");
                    const monitor = window.__pumaPostbackMonitor || {
                        lastKey: "",
                        stableSince: now,
                    };
                    if (monitor.lastKey !== stateKey) {
                        monitor.lastKey = stateKey;
                        monitor.stableSince = now;
                    }
                    window.__pumaPostbackMonitor = monitor;
                    return (
                        document.readyState !== "loading"
                        && stateKey.endsWith("|idle")
                        && (now - monitor.stableSince) >= idleMs
                    );
                }
                """,
                {"idleMs": idle_ms},
                timeout=self.timeout_ms,
            )
        except Exception:
            page.wait_for_timeout(1000)

    def _wait_for_filter_controls(self, page) -> None:
        for selector in (
            self.referencia_selector,
            self.local_selector,
            self.grau_ua_selector,
            self.atividade_ua_selector,
            self.visualizar_selector,
        ):
            if selector:
                page.locator(selector).first.wait_for(state="attached")

    def _ensure_required_filters(self, page, *, reference) -> dict[str, Any]:
        expected_reference = reference.strftime("%d/%m/%Y")
        expected_state = {
            "referencia_data_text": expected_reference,
            "local": "Capital",
            "grau_ua": "Unidade de Apoio",
            "atividade_ua": "Meio",
        }
        for attempt in range(3):
            referencia_aplicada = self._ensure_reference_date(page, reference=reference)
            self._ensure_select_option(page, self.local_selector, desired_label=expected_state["local"])
            self._ensure_select_option(page, self.grau_ua_selector, desired_label=expected_state["grau_ua"])
            self._ensure_select_option(
                page,
                self.atividade_ua_selector,
                desired_label=expected_state["atividade_ua"],
            )
            current_state = self._collect_filter_state(page, fallback_reference=referencia_aplicada)
            if self._filter_state_matches(current_state, expected_state):
                return current_state
            if attempt < 2:
                self._log(
                    "A página não preservou todos os filtros após o postback "
                    f"(estado atual: {current_state['referencia_data_text'] or '--'}, "
                    f"{current_state['local'] or '--'}, {current_state['grau_ua'] or '--'}, "
                    f"{current_state['atividade_ua'] or '--'}). Reaplicando."
                )
        raise RuntimeError(
            "Não foi possível manter os filtros iniciais do Projeto Puma antes de clicar em Visualizar."
        )

    def _collect_filter_state(self, page, *, fallback_reference) -> dict[str, Any]:
        reference_text = self._get_input_value(page, self.referencia_selector)
        return {
            "referencia_data": self._parse_reference_date(reference_text) or fallback_reference,
            "referencia_data_text": reference_text,
            "local": self._get_selected_label(page, self.local_selector),
            "grau_ua": self._get_selected_label(page, self.grau_ua_selector),
            "atividade_ua": self._get_selected_label(page, self.atividade_ua_selector),
        }

    def _filter_state_matches(self, current_state: dict[str, Any], expected_state: dict[str, str]) -> bool:
        return (
            _normalize_text(current_state.get("referencia_data_text")) == expected_state["referencia_data_text"]
            and _normalize_choice(current_state.get("local")) == _normalize_choice(expected_state["local"])
            and _normalize_choice(current_state.get("grau_ua")) == _normalize_choice(expected_state["grau_ua"])
            and _normalize_choice(current_state.get("atividade_ua")) == _normalize_choice(expected_state["atividade_ua"])
        )

    def _parse_reference_date(self, value: str) -> Any:
        try:
            return datetime.strptime(_normalize_text(value), "%d/%m/%Y").date()
        except ValueError:
            return None

    def _get_selected_label(self, page, selector: str) -> str:
        return _normalize_text(
            page.eval_on_selector(
                selector,
                """
                el => {
                    const option = el.selectedOptions && el.selectedOptions.length ? el.selectedOptions[0] : null;
                    return option ? (option.textContent || '') : '';
                }
                """,
            )
        )

    def _get_select_options(self, page, selector: str) -> list[dict[str, str]]:
        return page.eval_on_selector(
            selector,
            """
            el => Array.from(el.options).map(option => ({
                value: (option.value || '').trim(),
                label: (option.textContent || '').trim()
            }))
            """,
        )

    def _download_excel(self, page) -> dict[str, Any]:
        self._wait_for_postback_completion(page)
        trigger = page.locator(self.visualizar_selector).first
        trigger.wait_for(state="visible")
        self._log(f"Acionando o botão {self.action_button_label} para gerar o relatório.")
        trigger.click()
        self._wait_for_postback_completion(page)

        export_trigger = page.locator(self.export_excel_selector).first
        export_trigger.wait_for(state="visible")
        self._log("Acionando o botão Excel para baixar o relatório.")
        with page.expect_download(timeout=self.timeout_ms) as download_info:
            export_trigger.click()
        download = download_info.value
        filename = _normalize_text(download.suggested_filename) or "relatorio_projeto_puma.xlsx"
        with TemporaryDirectory() as tmp_dir:
            target = Path(tmp_dir) / filename
            download.save_as(str(target))
            content = target.read_bytes()
        return {
            "filename": filename,
            "content": content,
            "sha256": hashlib.sha256(content).hexdigest(),
        }


class ProjetoPumaUnidadesAdministrativasPlaywrightService(ProjetoPumaPlaywrightService):
    def __init__(
        self,
        *,
        logger: Callable[[str], None] | None = None,
        headless_override: bool | None = None,
        keep_open_on_error_seconds: int = 0,
    ) -> None:
        super().__init__(
            logger=logger,
            headless_override=headless_override,
            keep_open_on_error_seconds=keep_open_on_error_seconds,
        )
        self.base_url = _normalize_text(
            getattr(
                settings,
                "USUARIOS_PUMA_UNIDADES_URL",
                "https://www.tjsp.jus.br/RHF/Relatorios/RelatoriosWeb/Resolucao76CNJ/RelatorioUnidadesAdmTribunalJusticaSP.aspx?modo=SGRH",
            )
        )
        self.referencia_selector = ""
        self.local_selector = ""
        self.grau_ua_selector = _normalize_text(
            getattr(
                settings,
                "USUARIOS_PUMA_UNIDADES_GRAU_UA_SELECTOR",
                "select[name='ctl00$ctl00$ContentPlaceHolder1$cphFiltros$ctlGrauUA$ddlItem'], "
                "select[id='ctl00_ctl00_ContentPlaceHolder1_cphFiltros_ctlGrauUA_ddlItem'], "
                "select[name*='ctlGrauUA'], select[id*='ctlGrauUA'], "
                "select[name*='GrauUA'], select[id*='GrauUA']",
            )
        )
        self.atividade_ua_selector = _normalize_text(
            getattr(
                settings,
                "USUARIOS_PUMA_UNIDADES_ATIVIDADE_UA_SELECTOR",
                "select[name='ctl00$ctl00$ContentPlaceHolder1$cphFiltros$ctlAtividadeUA$ddlItem'], "
                "select[id='ctl00_ctl00_ContentPlaceHolder1_cphFiltros_ctlAtividadeUA_ddlItem'], "
                "select[name*='ctlAtividadeUA'], select[id*='ctlAtividadeUA'], "
                "select[name*='AtividadeUA'], select[id*='AtividadeUA']",
            )
        )
        self.visualizar_selector = _normalize_text(
            getattr(
                settings,
                "USUARIOS_PUMA_UNIDADES_PESQUISAR_SELECTOR",
                "input[name='ctl00$ctl00$ContentPlaceHolder1$btnPesquisar'], "
                "input[id='ctl00_ctl00_ContentPlaceHolder1_btnPesquisar'], "
                "input[type='image'][title*='Pesquisar'], input[id*='btnPesquisar'], "
                "button:has-text('Pesquisar'), a:has-text('Pesquisar')",
            )
        )
        self.export_excel_selector = _normalize_text(
            getattr(
                settings,
                "USUARIOS_PUMA_UNIDADES_EXPORT_EXCEL_SELECTOR",
                "input[name='ctl00$ctl00$ContentPlaceHolder1$ItnExcel'], "
                "input[id='ctl00_ctl00_ContentPlaceHolder1_ItnExcel'], "
                "input[type='image'][title*='Excel'], input[id*='ItnExcel'], input[name*='ItnExcel'], input[src*='excel']",
            )
        )
        self.action_button_label = "Pesquisar"

    def baixar_relatorio_excel(self, *, referencia=None) -> ProjetoPumaDownloadResult:
        PlaywrightTimeoutError, sync_playwright = _load_playwright_sync_api()
        ensure_playwright_ready()
        if not bool(getattr(settings, "USUARIOS_PUMA_AUTOMATION_ENABLED", False)):
            raise RuntimeError("USUARIOS_PUMA_AUTOMATION_ENABLED está desativado.")
        if not self.base_url:
            raise RuntimeError("USUARIOS_PUMA_UNIDADES_URL não configurado.")

        referencia_execucao = referencia or timezone.localdate()
        metadados: dict[str, Any] = {
            "base_url": self.base_url,
            "headless": self.headless,
            "report_type": "unidades_administrativas",
        }
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=self.headless)
            context = browser.new_context(ignore_https_errors=True, accept_downloads=True)
            page = context.new_page()
            page.set_default_timeout(self.timeout_ms)
            try:
                self._log("Abrindo o Portal de Relatórios do Projeto Puma.")
                page.goto(self.base_url, wait_until="domcontentloaded")
                self._ensure_authenticated(page)
                self._ensure_form_ready(page)
                filtros_aplicados = self._ensure_required_filters(page)
                download = self._download_excel(page)
                metadados.update(
                    {
                        "url_final": page.url,
                        "grau_ua": filtros_aplicados["grau_ua"],
                        "atividade_ua": filtros_aplicados["atividade_ua"],
                        "download_filename": download["filename"],
                    }
                )
                return ProjetoPumaDownloadResult(
                    filename=download["filename"],
                    content=download["content"],
                    sha256=download["sha256"],
                    referencia_data=referencia_execucao,
                    local="",
                    grau_ua=filtros_aplicados["grau_ua"],
                    atividade_ua=filtros_aplicados["atividade_ua"],
                    metadados=metadados,
                )
            except PlaywrightTimeoutError as exc:
                self._pause_for_visual_inspection_on_error(page)
                raise ProjetoPumaAutomationError(
                    f"Timeout na automação do Projeto Puma: {exc}",
                    metadados=metadados,
                ) from exc
            except Exception as exc:
                self._pause_for_visual_inspection_on_error(page)
                if isinstance(exc, ProjetoPumaAutomationError):
                    raise
                raise ProjetoPumaAutomationError(str(exc), metadados=metadados) from exc
            finally:
                context.close()
                browser.close()

    def _ensure_required_filters(self, page, *, reference=None) -> dict[str, Any]:
        expected_state = {
            "grau_ua": "Unidade de Apoio",
            "atividade_ua": "Meio",
        }
        for attempt in range(3):
            self._ensure_select_option(page, self.grau_ua_selector, desired_label=expected_state["grau_ua"])
            self._ensure_select_option(page, self.atividade_ua_selector, desired_label=expected_state["atividade_ua"])
            current_state = self._collect_filter_state(page)
            if self._filter_state_matches(current_state, expected_state):
                return current_state
            if attempt < 2:
                self._log(
                    "A página não preservou todos os filtros de Unidades Administrativas após o postback "
                    f"(estado atual: {current_state['grau_ua'] or '--'}, {current_state['atividade_ua'] or '--'}). "
                    "Reaplicando."
                )
        raise RuntimeError(
            "Não foi possível manter os filtros do relatório de Unidades Administrativas antes de clicar em Pesquisar."
        )

    def _collect_filter_state(self, page, *, fallback_reference=None) -> dict[str, Any]:
        return {
            "grau_ua": self._get_selected_label(page, self.grau_ua_selector),
            "atividade_ua": self._get_selected_label(page, self.atividade_ua_selector),
        }

    def _filter_state_matches(self, current_state: dict[str, str], expected_state: dict[str, str]) -> bool:
        return (
            _normalize_choice(current_state.get("grau_ua")) == _normalize_choice(expected_state["grau_ua"])
            and _normalize_choice(current_state.get("atividade_ua")) == _normalize_choice(expected_state["atividade_ua"])
        )
