COMPOSE		= docker compose

GREEN		= \033[0;32m
RED			= \033[0;31m
YELLOW		= \033[0;33m
CYAN		= \033[0;36m
RESET		= \033[0m

SSL			= ./infra/scripts/generate-ssl.sh

up: ssl
	@echo "$(GREEN)Starting CareFlow...$(RESET)"
	$(COMPOSE) up --build -d
	@echo "$(GREEN)CareFlow is running!$(RESET)"

down:
	@echo "$(YELLOW)Stopping containers...$(RESET)"
	$(COMPOSE) down
	@echo "$(YELLOW)Containers stopped.$(RESET)"

build:
	@echo "$(CYAN)Rebuilding all images...$(RESET)"
	$(COMPOSE) build --no-cache

logs:
	$(COMPOSE) logs -f

ssl:
	@chmod +x $(SSL)
	@$(SSL)

restart:
	$(COMPOSE) restart

status:
	$(COMPOSE) ps

clean:
	@echo "$(RED)Removing containers and volumes...$(RESET)"
	$(COMPOSE) down -v --remove-orphans
	@echo "$(RED)Clean complete.$(RESET)"

fclean:
	@echo "$(RED)Removing all CareFlow Docker artifacts and generated SSL certs...$(RESET)"
	$(COMPOSE) down -v --remove-orphans
	rm -f infra/nginx/ssl/careflow.crt infra/nginx/ssl/careflow.key
	@echo "$(RED)Full clean complete.$(RESET)"

re: fclean up

.PHONY: up down build logs restart status clean fclean re ssl
