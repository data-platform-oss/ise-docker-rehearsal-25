from dataclasses import dataclass

from jinja2 import Template

from iceberg_schema_evolution.models import IcebergSupportedObjectType


@dataclass(frozen=True)
class SQLTemplates:
    NAMESPACE_DDL_TEMPLATE: Template = Template("""
        CREATE DATABASE {{ database_name }}
        {%- if comment %}
        COMMENT '{{ comment }}'
        {%- endif %}
        {%- if location %}
        LOCATION '{{ location }}'
        {%- endif %}
        {%- if properties %}
        WITH DBPROPERTIES (
            {% for key, value in properties.items() %}
            '{{ key }}' = '{{ value }}'{% if not loop.last %},{% endif %}
            {% endfor %}
        )
        {%- endif %}
        ;
        """)
    TABLE_DDL_TEMPLATE: Template = Template("""
        CREATE TABLE {{ database_name }}.{{ table_name }} (
            {% for col in columns %}
            {{ col.name }} {{ col.type }}
            {%- if col.nullable is defined and col.nullable == false %} NOT NULL{% endif %}
            {%- if col.comment %} COMMENT '{{ col.comment }}'{% endif %}
            {%- if not loop.last %},{% endif %}
            {% endfor %}
        )
        USING {{ format }}
        {% if partitioning %}
        PARTITIONED BY (
            {{ partitioning | join(', ') }}
        )
        {% endif %}
        {% if sort_order %}
        WRITE ORDERED BY (
            {{ sort_order | join(', ') }}
        )
        {% endif %}
        {% if comment %}
        COMMENT '{{ comment }}'
        {% endif %}
        {% if properties %}
        TBLPROPERTIES (
            {% for key, value in properties.items() %}
            '{{ key }}' = '{{ value }}'{% if not loop.last %},{% endif %}
            {% endfor %}
        )
        {% endif %}
        ;
        """)


def convert(parsed_yaml_content: dict, object_type: IcebergSupportedObjectType) -> str:
    match object_type:
        case IcebergSupportedObjectType.NAMESPACE:
            return SQLTemplates.NAMESPACE_DDL_TEMPLATE.render(parsed_yaml_content)
        case IcebergSupportedObjectType.TABLE:
            return SQLTemplates.TABLE_DDL_TEMPLATE.render(parsed_yaml_content)
        case _:
            raise ValueError(f"Unsupported object type: {object_type}")
