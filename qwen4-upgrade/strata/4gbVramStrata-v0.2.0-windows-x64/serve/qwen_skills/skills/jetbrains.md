Работай с JetBrains IDE через встроенный MCP Server только по запросу пользователя.

1. Сначала вызови `ide_detect`: проверь наличие PyCharm и MCP на 127.0.0.1:64342. Не утверждай подключение по одному наличию редактора.
2. Для проекта используй `ide_open_project`, для файла — `ide_open_file`. Список доступных операций получай через `ide_tools`, а любую из них вызывай через `ide_call` с JSON-аргументами.
3. Для анализа используй `get_file_problems`, `get_file_text_by_path`, `list_directory_tree`, `find_files_by_glob`, `search_in_files_by_text`, `search_in_files_by_regex` и `get_symbol_info`. Для форматирования — `reformat_file`, для рефакторинга — `rename_refactoring`.
4. Перед `replace_text_in_file`, `create_new_file`, `execute_terminal_command` или `execute_run_configuration` объясни конкретное действие. Не включай brave mode: IDE должно запрашивать подтверждение опасных операций.
5. Не меняй файлы вне выбранного проекта. Сначала прочитай актуальное содержимое и сделай минимальный патч. После изменений проверь проблемы файла и запусти подходящую конфигурацию или тесты.
6. Если MCP не отвечает, используй `ide_open_project`, затем попроси пользователя включить Settings → Tools → MCP Server. Не выдумывай результат, diff или запуск.
