"""AssisTec Administração — o sistema de quem vende o AssisTec.

Cadastro das lojas, assinaturas, emissão de licenças, cadastro na Focus NFe e
controle das versões publicadas. Roda na máquina de quem vende, com banco
próprio, e é o único lugar onde existe a chave privada que assina as licenças.
"""

from .banco import caminho_padrao, conectar, pasta_de_dados
from .repositorio import Repositorio

__all__ = ["Repositorio", "caminho_padrao", "conectar", "pasta_de_dados"]
