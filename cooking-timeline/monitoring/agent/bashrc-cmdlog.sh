
# >>> yorijori-monitoring >>>
# 1) history에 시간을 남긴다  2) 명령을 칠 때마다 바로 파일에 저장한다
# 3) 친 명령을 시스템 로그(journal, 태그 cmdlog)로 보내 Grafana에서 볼 수 있게 한다
export HISTTIMEFORMAT='%F %T '
shopt -s histappend
__yj_log_cmd() {
  local line
  line=$(HISTTIMEFORMAT= history 1)
  if [ -z "$__yj_init" ]; then
    # 셸을 처음 열었을 때는 예전 마지막 명령이 다시 기록되지 않게 기준만 잡는다
    __yj_init=1
    __yj_last=$line
    return
  fi
  if [ -n "$line" ] && [ "$line" != "$__yj_last" ]; then
    __yj_last=$line
    logger -t cmdlog -- "user=$USER from=${SSH_CLIENT%% *} pwd=$PWD cmd=$(printf '%s' "$line" | sed 's/^ *[0-9]* *//')"
  fi
}
PROMPT_COMMAND="history -a; __yj_log_cmd${PROMPT_COMMAND:+; $PROMPT_COMMAND}"
# <<< yorijori-monitoring <<<
