"""Data import service for FlowTwin - CSV/Excel validation and import."""

import csv
import io
import math
import re
import zipfile
from collections import Counter
from datetime import date, datetime
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field
from openpyxl import load_workbook, Workbook
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.utils import get_column_letter
from werkzeug.utils import secure_filename

from app.models.product import Product
from app.models.supplier import Supplier
from app.models.sales import SalesRecord
from app.models.purchase_order import PurchaseOrder
from app.services.simulation_validation import MAX_IMPORT_ROWS, MAX_SIMULATION_OVERRIDE_DAYS
from bson import ObjectId


MAX_IMPORT_COLUMNS = 100
MAX_IMPORT_HEADER_LENGTH = 128
MAX_IMPORT_TEXT_LENGTH = 1000
MAX_IMPORT_IDENTIFIER_LENGTH = 128


class ImportFileError(Exception):
    """Expected fatal file-level validation error."""


@dataclass
class ImportError:
    """Represents a row-level import error."""
    row: int
    field: str
    message: str
    value: Any = None


@dataclass
class ImportResult:
    """Result of an import operation."""
    accepted: int = 0
    rejected: int = 0
    skipped: int = 0
    errors: List[ImportError] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    preview_data: List[Dict[str, Any]] = field(default_factory=list)
    validated_rows: List[Dict[str, Any]] = field(default_factory=list, repr=False)

    def has_errors(self) -> bool:
        return len(self.errors) > 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            'accepted': self.accepted,
            'rejected': self.rejected,
            'skipped': self.skipped,
            'errors': [
                {
                    'row': e.row,
                    'field': e.field,
                    'message': e.message,
                    'value': e.value[:120] if isinstance(e.value, str) else e.value,
                }
                for e in self.errors
            ],
            'warnings': self.warnings,
            'preview_data': self.preview_data[:10],  # Limit preview
        }


class ImportService:
    """Service for importing and validating CSV/Excel data."""

    # Expected columns for each entity type
    PRODUCT_COLUMNS = {
        'product_id': {'required': True, 'type': 'string'},
        'name': {'required': True, 'type': 'string'},
        'category': {'required': True, 'type': 'string'},
        'supplier_id': {'required': True, 'type': 'string'},
        'unit_purchase_cost': {'required': True, 'type': 'float', 'min': 0},
        'selling_price': {'required': True, 'type': 'float', 'min': 0},
        'current_stock': {'required': True, 'type': 'int', 'min': 0},
        'reorder_point': {'required': True, 'type': 'int', 'min': 0},
        'safety_stock': {'required': False, 'type': 'int', 'min': 0, 'default': 0},
        'avg_daily_demand': {'required': False, 'type': 'float', 'min': 0, 'default': 0},
        'unit_of_measure': {'required': False, 'type': 'string', 'default': 'units'},
    }

    SUPPLIER_COLUMNS = {
        'supplier_id': {'required': True, 'type': 'string'},
        'name': {'required': True, 'type': 'string'},
        'contact_person': {'required': False, 'type': 'string', 'default': ''},
        'email': {'required': False, 'type': 'string', 'default': ''},
        'phone': {'required': False, 'type': 'string', 'default': ''},
        'address': {'required': False, 'type': 'string', 'default': ''},
        'lead_time_days': {
            'required': False,
            'type': 'int',
            'min': 0,
            'max': MAX_SIMULATION_OVERRIDE_DAYS,
            'default': 7,
        },
        'payment_terms': {'required': False, 'type': 'string', 'default': 'Net 30'},
    }

    SALES_COLUMNS = {
        'product_id': {'required': True, 'type': 'string'},
        'date': {'required': True, 'type': 'date'},
        'units_sold': {'required': True, 'type': 'int', 'min': 0},
        'unit_price': {'required': False, 'type': 'float', 'min': 0},
        'revenue': {'required': False, 'type': 'float', 'min': 0},
    }

    PURCHASE_ORDER_COLUMNS = {
        'order_id': {'required': True, 'type': 'string'},
        'supplier_id': {'required': True, 'type': 'string'},
        'product_id': {'required': True, 'type': 'string'},
        'quantity': {'required': True, 'type': 'int', 'min': 1},
        'unit_cost': {'required': True, 'type': 'float', 'min': 0},
        'order_date': {'required': True, 'type': 'date'},
        'expected_date': {'required': False, 'type': 'date'},
        'status': {'required': False, 'type': 'string', 'default': 'ordered'},
        'notes': {'required': False, 'type': 'string', 'default': ''},
    }

    DATE_FORMATS = [
        '%Y-%m-%d',
        '%d/%m/%Y',
        '%d-%m-%Y',
        '%m/%d/%Y',
        '%Y/%m/%d',
    ]

    def __init__(self, business_id: str):
        self.business_id = business_id

    @staticmethod
    def file_extension(filename: str) -> str:
        """Return a safe extension, rejecting paths and control characters."""
        if (
            not isinstance(filename, str)
            or not filename
            or '/' in filename
            or '\\' in filename
            or any(ord(char) < 32 or ord(char) == 127 for char in filename)
        ):
            return ''
        safe_name = secure_filename(filename)
        return safe_name.rsplit('.', 1)[-1].lower() if '.' in safe_name else ''

    def parse_file(
        self,
        file_content: bytes,
        filename: str,
        entity_type: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], List[str]]:
        """Parse CSV or Excel file and return rows and any parsing errors."""
        try:
            extension = self.file_extension(filename)
            if extension == 'csv':
                rows = self._parse_csv(file_content, entity_type)
            elif extension == 'xlsx':
                if not zipfile.is_zipfile(io.BytesIO(file_content)):
                    raise ImportFileError('The file is not a valid XLSX workbook.')
                rows = self._parse_excel(file_content, entity_type)
            elif extension == 'xls':
                raise ImportFileError(
                    'Legacy XLS files are not supported. Save the workbook as XLSX or CSV.'
                )
            else:
                raise ImportFileError('Unsupported file format. Use CSV or XLSX.')
            return rows, []
        except ImportFileError as error:
            return [], [str(error)]
        except UnicodeDecodeError:
            return [], ['CSV files must use UTF-8 encoding (with or without a BOM).']
        except csv.Error:
            return [], ['The CSV file is malformed. Check its quoting and row separators.']
        except (InvalidFileException, zipfile.BadZipFile, OSError, ValueError):
            return [], ['Could not read the file. Check that it is a valid CSV or XLSX file.']
        except Exception:
            return [], ['Could not read the file. Check that it is a valid CSV or XLSX file.']

    def _parse_csv(
        self,
        content: bytes,
        entity_type: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Parse CSV file."""
        text = content.decode('utf-8-sig')
        if '\x00' in text:
            raise ImportFileError('CSV files cannot contain binary data.')
        reader = csv.reader(io.StringIO(text, newline=''), strict=True)
        try:
            headers = next(reader)
        except StopIteration:
            raise ImportFileError('The file is empty or has no header row.')

        headers = self._normalize_headers(headers)
        self._validate_headers(headers, entity_type)
        rows = []
        for values in reader:
            row_num = reader.line_num
            if not any(value.strip() for value in values):
                continue
            if len(rows) >= MAX_IMPORT_ROWS:
                raise ImportFileError(f'Imports cannot exceed {MAX_IMPORT_ROWS} data rows.')

            row_errors = []
            if len(values) != len(headers):
                row_errors.append({
                    'field': '_row',
                    'message': f'Expected {len(headers)} columns but found {len(values)}.',
                    'value': len(values),
                })
            row = {
                header: values[index].strip() if index < len(values) else None
                for index, header in enumerate(headers)
            }
            row_errors.extend(self._formula_cell_errors(row))
            row['_row_num'] = row_num
            if row_errors:
                row['_parse_errors'] = row_errors
            rows.append(row)
        if not rows:
            raise ImportFileError('The file contains a header but no data rows.')
        return rows

    def _parse_excel(self, content: bytes, entity_type: Optional[str] = None) -> List[Dict[str, Any]]:
        """Parse the selected entity sheet, or the active sheet as a fallback."""
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
        try:
            ws = wb.active
            if ws is None:
                raise ImportFileError('The workbook does not contain a readable worksheet.')
            sheet_name = {
                'products': 'Products',
                'suppliers': 'Suppliers',
                'sales': 'Sales',
                'purchase_orders': 'Purchase Orders',
            }.get(entity_type)
            if sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
            if ws.max_column and ws.max_column > MAX_IMPORT_COLUMNS:
                raise ImportFileError(
                    f'Worksheets cannot contain more than {MAX_IMPORT_COLUMNS} columns.'
                )
            if ws.max_row is not None and ws.max_row > MAX_IMPORT_ROWS + 1:
                raise ImportFileError(
                    f'Imports cannot exceed {MAX_IMPORT_ROWS} data rows.'
                )

            worksheet_rows = ws.iter_rows()
            try:
                header_cells = next(worksheet_rows)
            except StopIteration:
                raise ImportFileError('The worksheet is empty or has no header row.')
            headers = self._normalize_headers([cell.value for cell in header_cells])
            self._validate_headers(headers, entity_type)

            rows = []
            column_spec = self._columns_for_entity(entity_type) if entity_type else {}
            for row_num, cells in enumerate(worksheet_rows, start=2):
                values = [cell.value for cell in cells[:len(headers)]]
                if not any(
                    cell.value is not None and str(cell.value).strip()
                    for cell in cells
                ):
                    continue
                if len(rows) >= MAX_IMPORT_ROWS:
                    raise ImportFileError(
                        f'Imports cannot exceed {MAX_IMPORT_ROWS} data rows.'
                    )

                row_data = {
                    header: value.strip() if isinstance(value, str) else value
                    for header, value in zip(headers, values)
                }
                row_errors = []
                if any(
                    cell.value is not None and str(cell.value).strip()
                    for cell in cells[len(headers):]
                ):
                    row_errors.append({
                        'field': '_row',
                        'message': 'Data was found in a column with no header.',
                        'value': None,
                    })
                formula_fields = set()
                for header, cell in zip(headers, cells):
                    if cell.data_type == 'f':
                        formula_fields.add(header)
                        row_errors.append({
                            'field': header,
                            'message': 'Formula cells are not allowed. Replace the formula with a value.',
                            'value': '[formula]',
                        })
                    elif (
                        header in column_spec
                        and column_spec[header]['type'] == 'string'
                        and cell.value is not None
                        and not isinstance(cell.value, str)
                    ):
                        row_errors.append({
                            'field': header,
                            'message': 'Expected text. Format this cell as text and try again.',
                            'value': str(cell.value)[:120],
                        })
                row_errors.extend(
                    error for error in self._formula_cell_errors(row_data)
                    if error['field'] not in formula_fields
                )
                row_data['_row_num'] = row_num
                if row_errors:
                    row_data['_parse_errors'] = row_errors
                rows.append(row_data)
            if not rows:
                raise ImportFileError('The worksheet contains a header but no data rows.')
            return rows
        finally:
            wb.close()

    @staticmethod
    def _normalize_headers(headers: List[Any]) -> List[str]:
        """Normalize headers and reject blank or ambiguous column names."""
        while headers and (headers[-1] is None or not str(headers[-1]).strip()):
            headers.pop()
        if not headers or any(header is None or not str(header).strip() for header in headers):
            raise ImportFileError('The file must have a non-empty header for every column.')
        if any(len(str(header).strip()) > MAX_IMPORT_HEADER_LENGTH for header in headers):
            raise ImportFileError(
                f'Column headers must be no longer than {MAX_IMPORT_HEADER_LENGTH} characters.'
            )
        if len(headers) > MAX_IMPORT_COLUMNS:
            raise ImportFileError(
                f'Files cannot contain more than {MAX_IMPORT_COLUMNS} columns.'
            )
        normalized = [str(header).strip().lower().replace(' ', '_') for header in headers]
        duplicates = sorted(name for name, count in Counter(normalized).items() if count > 1)
        if duplicates:
            labels = ', '.join(name.replace('_', ' ').title() for name in duplicates)
            raise ImportFileError(f'Duplicate column headers: {labels}.')
        return normalized

    def _validate_headers(self, headers: List[str], entity_type: Optional[str]) -> None:
        """Reject missing required and unexpected columns before reading records."""
        if entity_type is None:
            return
        column_spec = self._columns_for_entity(entity_type)
        required = {
            name for name, spec in column_spec.items() if spec.get('required')
        }
        missing = sorted(required - set(headers))
        if missing:
            labels = ', '.join(name.replace('_', ' ').title() for name in missing)
            raise ImportFileError(f'Missing required column(s): {labels}.')
        unexpected = sorted(set(headers) - set(column_spec))
        if unexpected:
            labels = ', '.join(name.replace('_', ' ').title() for name in unexpected)
            raise ImportFileError(f'Unexpected column(s): {labels}.')

    @classmethod
    def _columns_for_entity(cls, entity_type: str) -> Dict[str, Dict[str, Any]]:
        columns = {
            'products': cls.PRODUCT_COLUMNS,
            'suppliers': cls.SUPPLIER_COLUMNS,
            'sales': cls.SALES_COLUMNS,
            'purchase_orders': cls.PURCHASE_ORDER_COLUMNS,
        }
        try:
            return columns[entity_type]
        except KeyError:
            raise ImportFileError(f'Unknown import type: {entity_type}.')

    @staticmethod
    def _formula_cell_errors(row: Dict[str, Any]) -> List[Dict[str, Any]]:
        errors = []
        for field_name, value in row.items():
            if not isinstance(value, str):
                continue
            candidate = value.lstrip()
            if (
                field_name == 'phone'
                and re.fullmatch(r'\+?[0-9][0-9\s().-]*', candidate)
            ):
                continue
            if candidate.startswith(('=', '+', '-', '@')):
                errors.append({
                    'field': field_name,
                    'message': 'Formula-like cell content is not allowed. Replace it with a plain value.',
                    'value': value[:120],
                })
        return errors

    def _record_identity(self, entity_type: str, row: Dict[str, Any]):
        if entity_type == 'products':
            field_name = 'product_id'
            value = row.get(field_name)
            identity = str(value).strip() if value is not None else ''
        elif entity_type == 'suppliers':
            field_name = 'supplier_id'
            value = row.get(field_name)
            identity = str(value).strip() if value is not None else ''
        elif entity_type == 'purchase_orders':
            field_name = 'order_id'
            value = row.get(field_name)
            identity = str(value).strip() if value is not None else ''
        elif entity_type == 'sales':
            field_name = 'date'
            product_id = row.get('product_id')
            sale_date = row.get('date')
            if isinstance(sale_date, (date, datetime)):
                date_key = sale_date.date().isoformat() if isinstance(sale_date, datetime) else sale_date.isoformat()
            else:
                date_key = str(sale_date).strip()
                for date_format in self.DATE_FORMATS:
                    try:
                        date_key = datetime.strptime(date_key, date_format).date().isoformat()
                        break
                    except ValueError:
                        continue
            identity = (
                f'{str(product_id).strip()}:{date_key}'
                if product_id is not None and date_key
                else ''
            )
        else:
            return None, None
        return (entity_type, identity) if identity else None, field_name

    def validate_and_preview(
        self,
        rows: List[Dict[str, Any]],
        entity_type: str,
        existing_products: List[Dict[str, Any]] = None,
        existing_suppliers: List[Dict[str, Any]] = None,
        existing_sales_keys: set = None,
        existing_order_ids: set = None,
        max_preview: int = 10
    ) -> ImportResult:
        """Validate rows and return preview with errors."""
        result = ImportResult()
        if not isinstance(rows, list):
            result.errors.append(ImportError(0, 'file', 'Import rows must be a list'))
            return result
        if len(rows) > MAX_IMPORT_ROWS:
            result.errors.append(ImportError(
                0,
                'file',
                f'Imports cannot exceed {MAX_IMPORT_ROWS} data rows.',
            ))
            result.rejected = len(rows)
            return result

        try:
            column_spec = self._columns_for_entity(entity_type)
        except ImportFileError:
            result.errors.append(ImportError(0, 'entity_type', f'Unknown entity type: {entity_type}'))
            return result

        # Build lookup sets for reference validation
        existing_product_ids = set(p['product_id'] for p in (existing_products or []))
        existing_supplier_ids = set(s['supplier_id'] for s in (existing_suppliers or []))

        seen_record_identities = set()
        seen_rows = set()
        for row in rows:
            row = dict(row)
            row_num = row.pop('_row_num', 0)
            parse_errors = row.pop('_parse_errors', [])
            identity, identity_field = self._record_identity(entity_type, row)
            row_fingerprint = tuple(
                (key, value.isoformat() if isinstance(value, (date, datetime)) else repr(value))
                for key, value in sorted(row.items())
            )
            duplicate_error = None
            if identity and identity in seen_record_identities:
                if row_fingerprint in seen_rows:
                    duplicate_error = ImportError(
                        row_num,
                        '_row',
                        'Duplicate row in this file.',
                    )
                else:
                    duplicate_error = ImportError(
                        row_num,
                        identity_field,
                        f'Duplicate {identity_field} in this file.',
                    )
            if identity:
                seen_record_identities.add(identity)
            seen_rows.add(row_fingerprint)

            validated_row, row_errors = self._validate_row(
                row, row_num, column_spec, entity_type,
                existing_product_ids, existing_supplier_ids, set(),
                existing_sales_keys or set(), existing_order_ids or set(),
            )
            row_errors = [
                ImportError(
                    row_num,
                    error['field'],
                    error['message'],
                    error.get('value'),
                )
                for error in parse_errors
            ] + row_errors
            if duplicate_error:
                row_errors.append(duplicate_error)

            if row_errors:
                result.errors.extend(row_errors)
                result.rejected += 1
            else:
                result.accepted += 1
                result.validated_rows.append(validated_row)
                if len(result.preview_data) < max_preview:
                    result.preview_data.append(validated_row)

        return result

    def _validate_row(
        self,
        row: Dict[str, Any],
        row_num: int,
        column_spec: Dict[str, Dict],
        entity_type: str,
        existing_product_ids: set,
        existing_supplier_ids: set,
        seen_ids: set,
        existing_sales_keys: set = None,
        existing_order_ids: set = None,
    ) -> Tuple[Dict[str, Any], List[ImportError]]:
        """Validate a single row."""
        errors = []
        validated = {}

        for col_name, spec in column_spec.items():
            value = row.get(col_name)
            required = spec.get('required', False)
            col_type = spec.get('type', 'string')
            default = spec.get('default')

            # Check required
            if required and (value is None or (isinstance(value, str) and not value.strip())):
                errors.append(ImportError(row_num, col_name, 'Required field is missing'))
                continue

            # Use default if missing
            if value is None or (isinstance(value, str) and not value.strip()):
                validated[col_name] = default
                continue

            # Type conversion and validation
            try:
                if col_type == 'string':
                    if isinstance(value, bool):
                        raise ValueError('Expected text')
                    string_value = str(value).strip()
                    max_length = (
                        MAX_IMPORT_IDENTIFIER_LENGTH
                        if col_name.endswith('_id')
                        else MAX_IMPORT_TEXT_LENGTH
                    )
                    if len(string_value) > max_length:
                        errors.append(ImportError(
                            row_num,
                            col_name,
                            f'Value must be no longer than {max_length} characters.',
                            string_value[:120],
                        ))
                    validated[col_name] = string_value
                elif col_type == 'int':
                    if isinstance(value, bool):
                        raise ValueError('Expected a whole number')
                    numeric_value = float(value)
                    if not math.isfinite(numeric_value) or not numeric_value.is_integer():
                        raise ValueError('Expected a finite whole number')
                    validated[col_name] = int(numeric_value)
                    min_val = spec.get('min')
                    if min_val is not None and validated[col_name] < min_val:
                        errors.append(ImportError(row_num, col_name, f'Value must be >= {min_val}', value))
                    max_val = spec.get('max')
                    if max_val is not None and validated[col_name] > max_val:
                        errors.append(ImportError(row_num, col_name, f'Value must be <= {max_val}', value))
                elif col_type == 'float':
                    if isinstance(value, bool):
                        raise ValueError('Expected a number')
                    validated[col_name] = float(value)
                    if not math.isfinite(validated[col_name]):
                        raise ValueError('Expected a finite number')
                    min_val = spec.get('min')
                    if min_val is not None and validated[col_name] < min_val:
                        errors.append(ImportError(row_num, col_name, f'Value must be >= {min_val}', value))
                    max_val = spec.get('max')
                    if max_val is not None and validated[col_name] > max_val:
                        errors.append(ImportError(row_num, col_name, f'Value must be <= {max_val}', value))
                elif col_type == 'date':
                    validated[col_name] = self._parse_date(value, row_num, col_name, errors)
                else:
                    validated[col_name] = value
            except (ValueError, OverflowError):
                errors.append(ImportError(
                    row_num,
                    col_name,
                    f'Invalid {col_type} value: {str(value)[:120]}',
                    str(value)[:120] if isinstance(value, str) else value,
                ))

        # Cross-field validation
        if not errors:
            self._cross_validate(
                validated, row_num, entity_type, existing_product_ids,
                existing_supplier_ids, seen_ids, errors,
                existing_sales_keys or set(), existing_order_ids or set(),
            )
            if not errors:
                if entity_type == 'products' and validated.get('product_id'):
                    seen_ids.add(validated['product_id'])
                elif entity_type == 'suppliers' and validated.get('supplier_id'):
                    seen_ids.add(validated['supplier_id'])

        return validated, errors

    def _parse_date(self, value: Any, row_num: int, field: str, errors: List[ImportError]) -> Optional[datetime]:
        """Parse date from various formats."""
        if isinstance(value, datetime):
            return value.replace(hour=0, minute=0, second=0, microsecond=0)

        if isinstance(value, date):
            return datetime.combine(value, datetime.min.time())

        if not isinstance(value, str):
            errors.append(ImportError(row_num, field, f'Date must be a string, got {type(value).__name__}', value))
            return None

        value = value.strip()
        for fmt in self.DATE_FORMATS:
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                continue

        display_value = value[:120]
        errors.append(ImportError(
            row_num,
            field,
            f'Invalid date format (use YYYY-MM-DD): {display_value}',
            display_value,
        ))
        return None

    def _cross_validate(
        self,
        row: Dict[str, Any],
        row_num: int,
        entity_type: str,
        existing_product_ids: set,
        existing_supplier_ids: set,
        seen_ids: set,
        errors: List[ImportError],
        existing_sales_keys: set = None,
        existing_order_ids: set = None,
    ):
        """Cross-field and reference validation."""
        if entity_type == 'products':
            # Check duplicate product_id
            pid = row.get('product_id')
            if pid in seen_ids:
                errors.append(ImportError(row_num, 'product_id', f'Duplicate product_id in import: {pid}', pid))
            if pid:
                seen_ids.add(pid)
            if pid in existing_product_ids:
                errors.append(ImportError(row_num, 'product_id', f'Product ID already exists: {pid}', pid))

            # Check supplier reference
            sup_id = row.get('supplier_id')
            if sup_id and sup_id not in existing_supplier_ids:
                errors.append(ImportError(row_num, 'supplier_id', f'Supplier not found: {sup_id}', sup_id))

            # Price should be >= cost
            cost = row.get('unit_purchase_cost', 0)
            price = row.get('selling_price', 0)
            if price < cost:
                errors.append(ImportError(row_num, 'selling_price', f'Selling price ({price}) below purchase cost ({cost})', price))

        elif entity_type == 'suppliers':
            # Check duplicate supplier_id
            sid = row.get('supplier_id')
            if sid in seen_ids:
                errors.append(ImportError(row_num, 'supplier_id', f'Duplicate supplier_id in import: {sid}', sid))
            if sid:
                seen_ids.add(sid)
            if sid in existing_supplier_ids:
                errors.append(ImportError(row_num, 'supplier_id', f'Supplier ID already exists: {sid}', sid))

            # Validate email format
            email = row.get('email', '')
            if email and not (
                email.count('@') == 1
                and '.' in email.rsplit('@', 1)[1]
                and not any(character.isspace() for character in email)
            ):
                errors.append(ImportError(row_num, 'email', f'Invalid email format: {email}', email))

        elif entity_type == 'sales':
            # Check product reference
            pid = row.get('product_id')
            if pid and pid not in existing_product_ids:
                errors.append(ImportError(row_num, 'product_id', f'Product not found: {pid}', pid))
            sale_date = row.get('date')
            sales_key = (pid, sale_date.date() if sale_date else None)
            if sales_key in seen_ids or sales_key in (existing_sales_keys or set()):
                errors.append(ImportError(row_num, 'date', 'A sales record for this product and date already exists', sale_date))
            if sale_date and sale_date.date() > datetime.utcnow().date():
                errors.append(ImportError(row_num, 'date', 'Sales date cannot be in the future', row['date']))
            seen_ids.add(sales_key)

        elif entity_type == 'purchase_orders':
            order_id = row.get('order_id')
            if order_id in seen_ids or order_id in (existing_order_ids or set()):
                errors.append(ImportError(row_num, 'order_id', f'Purchase order already exists: {order_id}', order_id))
            seen_ids.add(order_id)

            # Check supplier reference
            sid = row.get('supplier_id')
            if sid and sid not in existing_supplier_ids:
                errors.append(ImportError(row_num, 'supplier_id', f'Supplier not found: {sid}', sid))

            # Check product reference
            pid = row.get('product_id')
            if pid and pid not in existing_product_ids:
                errors.append(ImportError(row_num, 'product_id', f'Product not found: {pid}', pid))

            if row.get('status') not in {
                PurchaseOrder.STATUS_DRAFT,
                PurchaseOrder.STATUS_ORDERED,
                PurchaseOrder.STATUS_RECEIVED,
                PurchaseOrder.STATUS_CANCELLED,
            }:
                errors.append(ImportError(row_num, 'status', 'Unsupported purchase order status', row.get('status')))
            expected_date = row.get('expected_date')
            order_date = row.get('order_date')
            if expected_date and order_date and expected_date < order_date:
                errors.append(ImportError(row_num, 'expected_date', 'Expected date cannot be before order date', expected_date))

    def build_documents(
        self,
        rows: List[Dict[str, Any]],
        entity_type: str,
        business_id: ObjectId,
        supplier_ids: Dict[str, ObjectId] = None,
        product_ids: Dict[str, ObjectId] = None,
        product_prices: Dict[str, float] = None,
    ) -> Tuple[str, List[Dict[str, Any]]]:
        """Create Mongo documents using the existing model conventions."""
        supplier_ids = supplier_ids or {}
        product_ids = product_ids or {}
        product_prices = product_prices or {}
        now = datetime.utcnow()
        documents = []

        if entity_type == 'suppliers':
            collection_name = 'suppliers'
            for row in rows:
                supplier = Supplier(
                    business_id=business_id,
                    supplier_id=row['supplier_id'],
                    name=row['name'],
                    contact_person=row.get('contact_person', ''),
                    email=row.get('email', ''),
                    phone=row.get('phone', ''),
                    address=row.get('address', ''),
                    lead_time_days=row.get('lead_time_days', 7),
                    payment_terms=row.get('payment_terms', 'Net 30'),
                    _id=ObjectId(),
                )
                documents.append(supplier.to_dict())
        elif entity_type == 'products':
            collection_name = 'products'
            for row in rows:
                product = Product(
                    business_id=business_id,
                    product_id=row['product_id'],
                    name=row['name'],
                    category=row['category'],
                    supplier_id=supplier_ids[row['supplier_id']],
                    unit_purchase_cost=row['unit_purchase_cost'],
                    selling_price=row['selling_price'],
                    current_stock=row['current_stock'],
                    reorder_point=row['reorder_point'],
                    safety_stock=row.get('safety_stock', 0),
                    avg_daily_demand=row.get('avg_daily_demand', 0),
                    unit_of_measure=row.get('unit_of_measure', 'units'),
                    _id=ObjectId(),
                )
                documents.append(product.to_dict())
        elif entity_type == 'sales':
            collection_name = 'sales_records'
            for row in rows:
                product_id = product_ids[row['product_id']]
                unit_price = row.get('unit_price')
                if unit_price is None:
                    unit_price = product_prices[row['product_id']]
                revenue = row.get('revenue')
                if revenue is None:
                    revenue = row['units_sold'] * unit_price
                record = SalesRecord(
                    business_id=business_id,
                    product_id=product_id,
                    date=row['date'],
                    units_sold=row['units_sold'],
                    unit_price=unit_price,
                    revenue=revenue,
                    _id=ObjectId(),
                )
                documents.append(record.to_dict())
        elif entity_type == 'purchase_orders':
            collection_name = 'purchase_orders'
            for row in rows:
                order = PurchaseOrder(
                    business_id=business_id,
                    order_id=row['order_id'],
                    supplier_id=supplier_ids[row['supplier_id']],
                    items=[{
                        'product_id': product_ids[row['product_id']],
                        'quantity': row['quantity'],
                        'unit_cost': row['unit_cost'],
                    }],
                    order_date=row['order_date'],
                    expected_date=row.get('expected_date'),
                    status=row.get('status', PurchaseOrder.STATUS_ORDERED),
                    notes=row.get('notes', ''),
                    _id=ObjectId(),
                )
                documents.append(order.to_dict())
        else:
            raise ValueError(f'Unknown entity type: {entity_type}')

        for document in documents:
            document['created_at'] = now
            if 'updated_at' in document:
                document['updated_at'] = now
        return collection_name, documents

    def generate_template(self, entity_type: str) -> bytes:
        """Generate Excel template for the given entity type."""
        wb = Workbook()
        ws = wb.active

        if entity_type == 'products':
            columns = list(self.PRODUCT_COLUMNS.keys())
            ws.title = 'Products'
            # Add example row
            example = {
                'product_id': 'OIL001',
                'name': 'Sunflower Oil 1L',
                'category': 'Cooking Essentials',
                'supplier_id': 'SUP001',
                'unit_purchase_cost': 120.00,
                'selling_price': 150.00,
                'current_stock': 100,
                'reorder_point': 20,
                'safety_stock': 10,
                'avg_daily_demand': 10.0,
                'unit_of_measure': 'bottles',
            }
        elif entity_type == 'suppliers':
            columns = list(self.SUPPLIER_COLUMNS.keys())
            ws.title = 'Suppliers'
            example = {
                'supplier_id': 'SUP001',
                'name': 'Agro Foods Pvt Ltd',
                'contact_person': 'Ramesh Agrawal',
                'email': 'ramesh@agrofoods.in',
                'phone': '+91-9876543210',
                'address': 'Industrial Area, New Delhi',
                'lead_time_days': 3,
                'payment_terms': 'Net 15',
            }
        elif entity_type == 'sales':
            columns = list(self.SALES_COLUMNS.keys())
            ws.title = 'Sales'
            example = {
                'product_id': 'OIL001',
                'date': '2024-01-15',
                'units_sold': 10,
                'unit_price': 150.00,
                'revenue': 1500.00,
            }
        elif entity_type == 'purchase_orders':
            columns = list(self.PURCHASE_ORDER_COLUMNS.keys())
            ws.title = 'Purchase Orders'
            example = {
                'order_id': 'PO001',
                'supplier_id': 'SUP001',
                'product_id': 'OIL001',
                'quantity': 50,
                'unit_cost': 120.00,
                'order_date': '2024-01-10',
                'expected_date': '2024-01-13',
                'status': 'ordered',
                'notes': 'Regular restock',
            }
        else:
            raise ValueError(f'Unknown entity type: {entity_type}')

        # Write headers
        for col_idx, col_name in enumerate(columns, 1):
            cell = ws.cell(row=1, column=col_idx, value=col_name.replace('_', ' ').title())
            cell.font = cell.font.copy(bold=True)

        # Write example row
        for col_idx, col_name in enumerate(columns, 1):
            ws.cell(row=2, column=col_idx, value=example.get(col_name, ''))

        # Auto-fit columns
        for col_idx in range(1, len(columns) + 1):
            ws.column_dimensions[get_column_letter(col_idx)].width = 20

        # Save to bytes
        output = io.BytesIO()
        wb.save(output)
        output.seek(0)
        return output.read()

    def generate_combined_template(self) -> bytes:
        """Generate combined Excel template with all sheets."""
        wb = Workbook()

        templates = [
            ('Products', list(self.PRODUCT_COLUMNS.keys()), {
                'product_id': 'OIL001',
                'name': 'Sunflower Oil 1L',
                'category': 'Cooking Essentials',
                'supplier_id': 'SUP001',
                'unit_purchase_cost': 120.00,
                'selling_price': 150.00,
                'current_stock': 100,
                'reorder_point': 20,
                'safety_stock': 10,
                'avg_daily_demand': 10.0,
                'unit_of_measure': 'bottles',
            }),
            ('Suppliers', list(self.SUPPLIER_COLUMNS.keys()), {
                'supplier_id': 'SUP001',
                'name': 'Agro Foods Pvt Ltd',
                'contact_person': 'Ramesh Agrawal',
                'email': 'ramesh@agrofoods.in',
                'phone': '+91-9876543210',
                'address': 'Industrial Area, New Delhi',
                'lead_time_days': 3,
                'payment_terms': 'Net 15',
            }),
            ('Sales', list(self.SALES_COLUMNS.keys()), {
                'product_id': 'OIL001',
                'date': '2024-01-15',
                'units_sold': 10,
                'unit_price': 150.00,
                'revenue': 1500.00,
            }),
            ('Purchase Orders', list(self.PURCHASE_ORDER_COLUMNS.keys()), {
                'order_id': 'PO001',
                'supplier_id': 'SUP001',
                'product_id': 'OIL001',
                'quantity': 50,
                'unit_cost': 120.00,
                'order_date': '2024-01-10',
                'expected_date': '2024-01-13',
                'status': 'ordered',
                'notes': 'Regular restock',
            }),
        ]

        for sheet_name, columns, example in templates:
            if sheet_name == 'Products':
                ws = wb.active
                ws.title = sheet_name
            else:
                ws = wb.create_sheet(title=sheet_name)

            # Write headers
            for col_idx, col_name in enumerate(columns, 1):
                cell = ws.cell(row=1, column=col_idx, value=col_name.replace('_', ' ').title())
                cell.font = cell.font.copy(bold=True)

            # Write example row
            for col_idx, col_name in enumerate(columns, 1):
                ws.cell(row=2, column=col_idx, value=example.get(col_name, ''))

            # Auto-fit columns
            for col_idx in range(1, len(columns) + 1):
                ws.column_dimensions[get_column_letter(col_idx)].width = 20

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)
        return output.read()