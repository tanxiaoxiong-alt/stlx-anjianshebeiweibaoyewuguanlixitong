"""安检维保业务管理系统

新架构分层：
    server/  FastAPI 后端（REST API + 前端静态资源托管）
    web/     Vue 3 + Element Plus 前端（构建产物 web/dist）
    app/     数据模型与业务服务（models / paths / services / utils），被 server 复用
"""
