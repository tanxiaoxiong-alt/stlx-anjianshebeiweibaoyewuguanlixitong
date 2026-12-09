"""自定义字段服务层：管理各业务模块的动态扩展字段"""
import json
from typing import Any, Dict, List
from app.models import CustomFieldDef


def list_fields(module: str) -> List[CustomFieldDef]:
    """获取指定模块的所有自定义字段定义，按 sort_order 排序"""
    return (CustomFieldDef.select()
            .where(CustomFieldDef.module == module)
            .order_by(CustomFieldDef.sort_order, CustomFieldDef.id))


def get_field(module: str, field_key: str) -> CustomFieldDef | None:
    """根据模块和字段键获取单个字段定义"""
    return CustomFieldDef.get_or_none(
        (CustomFieldDef.module == module) & (CustomFieldDef.field_key == field_key)
    )


def create_field(module: str, field_key: str, field_label: str,
                 field_type: str = "text", options: str = "",
                 required: bool = False, show_in_list: bool = True,
                 sort_order: int = 0, remark: str = "") -> CustomFieldDef:
    """创建自定义字段定义"""
    return CustomFieldDef.create(
        module=module, field_key=field_key, field_label=field_label,
        field_type=field_type, options=options, required=required,
        show_in_list=show_in_list, sort_order=sort_order, remark=remark
    )


def update_field(field_id: int, **kwargs) -> bool:
    """更新自定义字段定义"""
    row = CustomFieldDef.get_or_none(CustomFieldDef.id == field_id)
    if not row:
        return False
    for k, v in kwargs.items():
        setattr(row, k, v)
    row.save()
    return True


def delete_field(field_id: int) -> bool:
    """删除自定义字段定义"""
    row = CustomFieldDef.get_or_none(CustomFieldDef.id == field_id)
    if not row:
        return False
    row.delete_instance()
    return True


def parse_custom_data(record) -> Dict[str, Any]:
    """从记录的 custom_data 字段解析出自定义字段值字典

    容错：模型没有 custom_data 字段（如 CustomFieldDef 自身）时返回 {}，
    不让调用方（列表渲染、编辑表单）因属性不存在而中断。
    """
    try:
        raw = getattr(record, "custom_data", None)
        return json.loads(raw or "{}")
    except (json.JSONDecodeError, TypeError, AttributeError, ValueError):
        return {}


def save_custom_data(record, values: Dict[str, Any]) -> None:
    """将自定义字段值字典保存到记录的 custom_data 字段"""
    record.custom_data = json.dumps(values, ensure_ascii=False)
    record.save()


def get_field_value(record, field_def: CustomFieldDef) -> Any:
    """获取记录中某个字段的自定义值"""
    data = parse_custom_data(record)
    return data.get(field_def.field_key, "")


def set_field_value(record, field_def: CustomFieldDef, value: Any) -> None:
    """设置记录中某个字段的自定义值"""
    data = parse_custom_data(record)
    data[field_def.field_key] = value
    record.custom_data = json.dumps(data, ensure_ascii=False)