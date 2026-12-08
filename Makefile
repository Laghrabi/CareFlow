COMPOSE		= docker compose
ENV_FILE	= .env

GREEN		= \033[0;32m
RED			= \033[0;31m
YELLOW		= \033[0;33m
CYAN		= \033[0;36m
RESET		= \033[0m

SSL			= ./infra/scripts/generate-ssl.sh

up: env-check ssl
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

env-check:
	@if [ -d $(ENV_FILE) ]; then rmdir $(ENV_FILE); fi
	@if [ ! -f $(ENV_FILE) ]; then \
		echo "$(YELLOW)No $(ENV_FILE) found. Creating from .env.example...$(RESET)"; \
		cp .env.example $(ENV_FILE); \
	fi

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
	$(COMPOSE) down -v --rmi local --remove-orphans
	rm -f infra/nginx/ssl/careflow.crt infra/nginx/ssl/careflow.key
	@echo "$(RED)Full clean complete.$(RESET)"

re: fclean up

.PHONY: up down build logs restart status clean fclean re env-check ssl
