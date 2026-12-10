# The admin console's build is not in the package: the host's receiver (daylex-admin-release) publishes it under
# /opt/daylex/admin-assets and links it into the package as daylex_server/admin_dist, where operations_api.STATIC serves
# it. Sourced by install.sh and rollout-api.sh, the two that replace the package. Without the link /admin answers 500
# and the receiver refuses the next build: on 09-12 install.sh dropped it and three rollouts carried the absence along.
readonly admin_console=daylex_server/admin_dist

# carry_admin_console FROM TO: the console's link of the package in FROM, put into the package in TO.
carry_admin_console() {
  if test -L "$1/$admin_console"; then
    rm -rf "${2:?}/$admin_console"
    cp -P "$1/$admin_console" "$2/$admin_console"
  fi
}
