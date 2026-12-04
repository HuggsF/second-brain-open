"""Classe de risco de cada ferramenta."""
from enum import Enum
from typing import Dict


class ToolClass(str, Enum):
    READ = "READ"
    WRITE_LOCAL = "WRITE_LOCAL"
    PROD_READ = "PROD_READ"
    PROD_MUTATING = "PROD_MUTATING"
    PAID = "PAID"  # chamada paga: automática só até o limite; acima, o mantenedor decide
    EXTERNAL_SEND = "EXTERNAL_SEND"  # mensagem que sai para fora: sempre pede o ok


TOOL_CLASSES: Dict[str, ToolClass] = {
    "search_knowledge_base": ToolClass.READ,
    "get_adr": ToolClass.READ,
    "get_brain_status": ToolClass.READ,
    "list_rules": ToolClass.READ,
    "get_rule_evidence": ToolClass.READ,
    "get_system_architecture": ToolClass.READ,
    "read_vault_file": ToolClass.READ,
    "list_proposals": ToolClass.READ,
    "estado_demanda": ToolClass.READ,
    "propose_note": ToolClass.WRITE_LOCAL,
    "abrir_demanda": ToolClass.WRITE_LOCAL,  # só o banco local de demandas, em intake
    "record_test_execution": ToolClass.WRITE_LOCAL,
    "run_safe_command": ToolClass.PROD_READ,
}
