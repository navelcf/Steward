测试 key 打通，不用去 Cloudflare 后台

Cloudflare 官方给了永久测试 key，\*\*任何 token 都返回成功\*\*，专门用来本地联调：



Site Key   : 1x00000000000000000000AA

Secret Key : 1x0000000000000000000000000000000AA



git stash push -u -m "turnstile-on-register 旧方案（弃用）"

git status --short      # 应该为空

