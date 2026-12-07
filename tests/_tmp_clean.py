"""按 ID 精确清理 _tmp_icon_color.py 残留的测试记录（id 2-5，保留用户数据 id=1）"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.models import init_db, Attachment, Logistics
init_db()

# 先看 LIKE 为何失效（诊断用）
like_cnt = Logistics.select().where(
    Logistics.project_name.like("%___TEST___%")).count()
print(f"LIKE '%___TEST___%' 命中: {like_cnt} 行")

# 保留 id=1（用户真实记录，含其上传的附件）；删除测试残留 2-5
for lid in (2, 3, 4, 5):
    Attachment.delete().where(Attachment.biz_type == "logistics",
                              Attachment.biz_id == lid).execute()
    Logistics.delete().where(Logistics.id == lid).execute()
    print(f"已删除测试记录 id={lid}")

# 最终核验
print("剩余物流记录:")
for l in Logistics.select().order_by(Logistics.id):
    n = Attachment.select().where(Attachment.biz_type == "logistics",
                                  Attachment.biz_id == l.id).count()
    print(f"  id={l.id} 项目={l.project_name!r} 附件={n}")