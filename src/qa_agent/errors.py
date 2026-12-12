"""Erros de domínio. A CLI traduz cada um num código de saída."""


class QaAgentError(Exception):
    """Base dos erros que a CLI mostra sem stack trace."""


class UsageError(QaAgentError):
    """Argumento ou combinação de opções inválida."""


class SafetyError(QaAgentError):
    """O caminho ou o conteúdo gerado saiu do que a CLI permite."""


class PatchError(QaAgentError):
    """O unified diff não aplica no arquivo atual."""


class ContractError(QaAgentError):
    """A resposta do modelo não segue o JSON combinado."""


class LlmError(QaAgentError):
    """A chamada ao OpenRouter falhou antes de um JSON válido."""


class ConfigError(QaAgentError):
    """Falta configuração local, em geral a chave da API."""
