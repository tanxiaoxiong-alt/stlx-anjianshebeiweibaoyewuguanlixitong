"""列出物流表全部记录"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.models import init_db, Logistics, Attachment
init_db()

for l in Logistics.select().order_by(Logistics.id):
    atts = Attachment.select().where(Attachment.biz_type == "logistics",
                                     Attachment.biz_id == l.id).count()
    print(f"id={l.id} 项目={l.project_name!r:30s} 日期={l.expense_date} 附件={atts}")
print("合计:", Logistics.select().count())