# Exemplo do piloto

- Consulte o cabeçalho-mapa da entrada de um módulo antes de editar, a responsabilidade e os testes vinculados.
- Pagamento só usa pedidos pela interface pública; não importe arquivos internos de outro módulo.
- Dê nomes de domínio aos arquivos onde fizer sentido dividir. Não use `parte1`, `utils2`, `01` ou nomes sem responsabilidade.
- Escreva comentários sobre decisões, invariantes e armadilhas. Não narre operações óbvias.
- Preserve comportamento com testes. Se tocar legado acima do teto fora de emergência, primeiro caracterize, depois desmembre por responsabilidade.
