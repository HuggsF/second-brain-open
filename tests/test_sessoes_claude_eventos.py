import json
import unittest
from pathlib import Path

from core.sessoes_claude.eventos import Evento, traduzir

FIXTURES = Path(__file__).parent / "fixtures" / "claude_stream"


def _eventos(nome):
    linhas = (FIXTURES / f"{nome}.jsonl").read_text(encoding="utf-8").splitlines()
    return [traduzir(linha) for linha in linhas if linha.strip()]


def _linha(**campos):
    return json.dumps(campos)


class TraduzirTest(unittest.TestCase):
    def test_conversa_simples_vira_inicio_texto_fim(self):
        eventos = _eventos("conversa_simples")
        self.assertEqual([e.tipo for e in eventos], ["inicio", "texto", "cota", "fim"])
        sessao = json.loads((FIXTURES / "conversa_simples.jsonl").read_text(encoding="utf-8").splitlines()[0])["session_id"]
        self.assertEqual(eventos[0].session_id, sessao)
        self.assertEqual(eventos[1].dados["texto"], "OK")
        self.assertTrue(eventos[-1].final)
        self.assertFalse(eventos[-1].dados["is_error"])
        self.assertEqual(eventos[-1].dados["turnos"], 1)

    def test_cota_traz_tipo_volta_e_utilizacao(self):
        cota = _eventos("conversa_simples")[2]
        self.assertEqual(cota.dados["tipo"], "five_hour")
        self.assertEqual(cota.dados["volta"], "2026-12-04T20:30:00+00:00")
        self.assertEqual(cota.dados["utilizacao"], {"five_hour": 0.05, "seven_day": 0.04})
        self.assertFalse(cota.final)

    def test_ferramenta_negada_aparece(self):
        eventos = _eventos("ferramenta_negada")
        ferramentas = [e for e in eventos if e.tipo == "ferramenta"]
        self.assertEqual(ferramentas[0].dados["nome"], "Bash")
        resultados = [e for e in eventos if e.tipo == "resultado_ferramenta"]
        self.assertTrue(resultados[0].dados["is_error"])
        self.assertEqual(eventos[-1].tipo, "fim")

    def test_linha_que_nao_e_json_vira_desconhecido(self):
        e = traduzir("isto nao e json")
        self.assertEqual(e.tipo, "desconhecido")
        self.assertFalse(e.final)

    def test_tipo_novo_vira_desconhecido(self):
        self.assertEqual(traduzir(_linha(type="algo_novo")).tipo, "desconhecido")
        self.assertEqual(traduzir(_linha(type="system", subtype="post_turn_summary")).tipo, "desconhecido")
        self.assertEqual(traduzir("[1, 2]").tipo, "desconhecido")

    def test_api_retry(self):
        e = traduzir(_linha(type="system", subtype="api_retry", error="overloaded", session_id="s"))
        self.assertEqual((e.tipo, e.dados["error"], e.session_id), ("nova_tentativa", "overloaded", "s"))

    def test_segredo_no_texto_e_mascarado(self):
        linha = _linha(type="assistant", message={"content": [{"type": "text", "text": "ANTHROPIC_API_KEY=sk-ant-xxx"}]})
        self.assertNotIn("sk-ant", json.dumps(traduzir(linha).dados))
        linha = _linha(type="system", subtype="novo", extra="sk-ant-api03-abc_DEF-123")
        self.assertNotIn("sk-ant", json.dumps(traduzir(linha).dados))

    def test_limite_uso_pelo_texto(self):
        e = traduzir('{"type":"result","is_error":true,"result":"You\'ve hit your session limit \u00b7 resets 3:45pm"}')
        self.assertEqual(e.tipo, "limite_uso")
        self.assertTrue(e.final)
        self.assertEqual(e.dados["volta"], "3:45pm")

    def test_limite_uso_pelo_status_do_rate_limit_event(self):
        info = {"status": "rejected", "resetsAt": 1796416200, "rateLimitType": "five_hour"}
        e = traduzir(_linha(type="rate_limit_event", rate_limit_info=info, session_id="s"))
        self.assertEqual(e.tipo, "limite_uso")
        self.assertTrue(e.final)
        self.assertEqual(e.dados["volta"], "2026-12-04T20:30:00+00:00")  # epoch vira ISO-8601 UTC

    def test_rate_limit_allowed_e_allowed_warning_viram_cota_nao_final(self):
        for status in ("allowed", "allowed_warning", "algo_novo"):
            info = {"status": status, "resetsAt": 1796416200, "rateLimitType": "five_hour"}
            e = traduzir(_linha(type="rate_limit_event", rate_limit_info=info, session_id="s"))
            self.assertEqual((e.tipo, e.final), ("cota", False), status)

    def test_resultado_de_ferramenta_corta_em_4000(self):
        bloco = {"type": "tool_result", "content": "a" * 5000, "tool_use_id": "t"}
        e = traduzir(_linha(type="user", message={"content": [bloco]}))
        self.assertEqual(len(e.dados["saida"]), 4000)

    def test_varios_blocos_vao_em_blocos(self):
        msg = {"content": [{"type": "text", "text": "a"}, {"type": "tool_use", "name": "Read", "input": {}}]}
        e = traduzir(_linha(type="assistant", message=msg))
        self.assertEqual(e.tipo, "texto")
        self.assertEqual(e.dados["blocos"][0]["nome"], "Read")

    def test_evento_e_imutavel(self):
        with self.assertRaises(Exception):
            Evento("x", {}, None, False).tipo = "y"
