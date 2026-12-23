"""Data import routes for FlowTwin."""

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import login_required, current_user
import io
import hashlib
from datetime import datetime
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from app.extensions import mongo

from app.services.demo_data import DemoDataService
from app.services.import_service import ImportService
from app.services.business_data import (
    BusinessAccessError,
    BusinessDataService,
    BusinessDataUnavailable,
)

import_bp = Blueprint('import_data', __name__)

UNIQUE_IMPORT_INDEXES = {
    'products': ([('business_id', 1), ('product_id', 1)], 'business_product_id'),
    'suppliers': ([('business_id', 1), ('supplier_id', 1)], 'business_supplier_id'),
    'sales': ([('business_id', 1), ('product_id', 1), ('date', 1)], 'business_product_date'),
    'purchase_orders': ([('business_id', 1), ('order_id', 1)], 'business_order_id'),
}

DEFAULT_MAX_IMPORT_FILE_SIZE = 10 * 1024 * 1024


def _read_import_upload(file):
    """Validate upload metadata and read at most the configured import limit."""
    filename = file.filename or ''
    if not filename:
        return None, 'No file selected.'

    extension = ImportService.file_extension(filename)
    allowed = current_app.config.get('ALLOWED_EXTENSIONS', {'csv', 'xlsx'})
    if extension not in {'csv', 'xlsx'} or extension not in allowed:
        return None, 'Invalid file type. Allowed: CSV, XLSX.'

    max_size = current_app.config.get(
        'MAX_IMPORT_FILE_SIZE',
        DEFAULT_MAX_IMPORT_FILE_SIZE,
    )
    content = file.stream.read(max_size + 1)
    if len(content) > max_size:
        return None, (
            f'File too large. Maximum import file size is {max_size // (1024 * 1024)} MB.'
        )
    return (filename, content), None


@import_bp.route('/')
@login_required
def import_index():
    """Data import page."""
    return render_template('import_data/index.html')


@import_bp.route('/template/<entity_type>')
@login_required
def download_template(entity_type):
    """Download CSV/Excel template for an entity type."""
    valid_types = ['products', 'suppliers', 'sales', 'purchase_orders', 'combined']
    if entity_type not in valid_types:
        flash('Invalid template type.', 'error')
        return redirect(url_for('import_data.import_index'))

    import_service = ImportService(business_id=str(current_user.business_id or 'demo'))

    if entity_type == 'combined':
        file_content = import_service.generate_combined_template()
        filename = 'flowtwin_import_template.xlsx'
    else:
        file_content = import_service.generate_template(entity_type)
        filename = f'flowtwin_{entity_type}_template.xlsx'

    return send_file(
        io.BytesIO(file_content),
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=filename
    )


@import_bp.route('/preview', methods=['POST'])
@login_required
def preview_import():
    """Preview and validate import file."""
    if 'file' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400

    file = request.files['file']
    entity_type = request.form.get('entity_type', 'products')
    if entity_type not in {'products', 'suppliers', 'sales', 'purchase_orders'}:
        return jsonify({'error': 'Choose a supported import type.'}), 400
    if request.form.get('replace_existing', 'false').lower() == 'true':
        return jsonify({'error': 'Replacing existing records is not supported. Imports only add new records.'}), 400

    upload, upload_error = _read_import_upload(file)
    if upload_error:
        return jsonify({'error': upload_error}), 400
    filename, file_content = upload
    import_service = ImportService(business_id=str(current_user.business_id or 'demo'))

    rows, parse_errors = import_service.parse_file(file_content, filename, entity_type)

    if parse_errors:
        return jsonify({'error': parse_errors[0], 'fatal_error': parse_errors[0]}), 400

    if BusinessDataService.is_demo_session():
        demo_data = DemoDataService.get_all_demo_data()
        existing_products = demo_data['products']
        existing_suppliers = demo_data['suppliers']
        existing_sales_keys = set()
        existing_order_ids = set()
    else:
        try:
            business_id, _ = BusinessDataService.require_current_business(for_import=True)
            existing_products, existing_suppliers, existing_sales_keys, existing_order_ids, _, _, _ = (
                _get_import_references(mongo.db, business_id)
            )
        except BusinessAccessError as error:
            return jsonify({'error': str(error)}), 403
        except BusinessDataUnavailable:
            return jsonify({'error': 'MongoDB is unavailable. No data was changed.'}), 503
        except Exception as error:
            current_app.logger.error('Import preview database lookup failed (%s).', type(error).__name__)
            return jsonify({'error': 'Business data could not be loaded for validation.'}), 503

    result = import_service.validate_and_preview(
        rows, entity_type,
        existing_products=existing_products,
        existing_suppliers=existing_suppliers,
        existing_sales_keys=existing_sales_keys,
        existing_order_ids=existing_order_ids,
    )

    return jsonify(result.to_dict())


@import_bp.route('/confirm', methods=['POST'])
@login_required
def confirm_import():
    """Validate and persist an append-only import for the authenticated business."""
    try:
        business_id, _ = BusinessDataService.require_current_business(for_import=True)
    except BusinessAccessError as error:
        return jsonify({'error': str(error)}), 403
    except BusinessDataUnavailable:
        return jsonify({'error': 'MongoDB is unavailable. No data was changed.'}), 503

    if 'file' not in request.files:
        return jsonify({'error': 'No file uploaded. No data was changed.'}), 400
    file = request.files['file']
    entity_type = request.form.get('entity_type', 'products')
    if entity_type not in {'products', 'suppliers', 'sales', 'purchase_orders'}:
        return jsonify({'error': 'Choose a supported import type. No data was changed.'}), 400
    if request.form.get('replace_existing', 'false').lower() == 'true':
        return jsonify({'error': 'Replacing existing records is not supported. No data was changed.'}), 400
    upload, upload_error = _read_import_upload(file)
    if upload_error:
        return jsonify({'error': f'{upload_error} No data was changed.'}), 400
    filename, file_content = upload
    content_hash = hashlib.sha256(file_content).hexdigest()
    batch_id = hashlib.sha256(
        f'{business_id}:{entity_type}:{content_hash}'.encode('utf-8')
    ).hexdigest()
    database = mongo.db
    import_service = ImportService(business_id=str(business_id))
    rows, parse_errors = import_service.parse_file(file_content, filename, entity_type)
    if parse_errors:
        return jsonify({
            'error': f'{parse_errors[0]} No data was changed.',
            'fatal_error': parse_errors[0],
        }), 400

    try:
        (
            existing_products,
            existing_suppliers,
            existing_sales_keys,
            existing_order_ids,
            supplier_ids,
            product_ids,
            product_prices,
        ) = _get_import_references(database, business_id)
    except Exception as error:
        current_app.logger.error('Import validation lookup failed (%s).', type(error).__name__)
        return jsonify({'error': 'Business data could not be loaded for validation. No data was changed.'}), 503

    index_fields, index_name = UNIQUE_IMPORT_INDEXES[entity_type]
    collection_names = {
        'sales': 'sales_records',
    }
    try:
        database[collection_names.get(entity_type, entity_type)].create_index(
            index_fields,
            unique=True,
            name=index_name,
        )
    except Exception as error:
        current_app.logger.error('Import duplicate protection setup failed (%s).', type(error).__name__)
        return jsonify({
            'error': 'Duplicate protection could not be enforced for this business. No data was changed.',
        }), 503

    try:
        database.import_batches.insert_one({
            '_id': batch_id,
            'business_id': business_id,
            'entity_type': entity_type,
            'content_hash': content_hash,
            'status': 'pending',
            'created_at': datetime.utcnow(),
        })
    except DuplicateKeyError:
        return jsonify({
            'error': 'This file was already submitted for this business. No records were changed.',
        }), 409
    except Exception as error:
        current_app.logger.error('Import batch reservation failed (%s).', type(error).__name__)
        return jsonify({'error': 'The import could not be reserved. No data was changed.'}), 503

    result = import_service.validate_and_preview(
        rows,
        entity_type,
        existing_products=existing_products,
        existing_suppliers=existing_suppliers,
        existing_sales_keys=existing_sales_keys,
        existing_order_ids=existing_order_ids,
    )
    if result.rejected or not result.accepted:
        if not _release_import_batch(database, batch_id, business_id):
            return jsonify({
                'error': 'No records were saved, but this import could not be released for retry. Contact support.',
                **result.to_dict(),
            }), 503
        response = result.to_dict()
        response['error'] = 'Correct all invalid rows and preview the file again. No records were saved.'
        return jsonify(response), 422

    try:
        collection_name, documents = import_service.build_documents(
            result.validated_rows,
            entity_type,
            business_id,
            supplier_ids=supplier_ids,
            product_ids=product_ids,
            product_prices=product_prices,
        )
    except (KeyError, TypeError, ValueError):
        if not _release_import_batch(database, batch_id, business_id):
            return jsonify({
                'error': 'No records were saved, but this import could not be released for retry. Contact support.',
            }), 503
        return jsonify({'error': 'The validated file could not be prepared. No data was changed.'}), 422

    inserted_ids = []
    try:
        collection = database[collection_name]
        for document in documents:
            collection.insert_one(document)
            inserted_ids.append(document['_id'])
        database.import_batches.update_one(
            {'_id': batch_id, 'business_id': business_id},
            {'$set': {'status': 'completed', 'completed_at': datetime.utcnow(), 'imported': len(inserted_ids)}},
        )
    except Exception as error:
        current_app.logger.error('Import persistence failed (%s).', type(error).__name__)
        rollback_failed = False
        for document in documents:
            try:
                collection.delete_one({
                    '_id': document['_id'],
                    'business_id': business_id,
                })
            except Exception as rollback_error:
                rollback_failed = True
                current_app.logger.error('Import rollback failed (%s).', type(rollback_error).__name__)

        if rollback_failed:
            try:
                database.import_batches.update_one(
                    {'_id': batch_id, 'business_id': business_id},
                    {'$set': {'status': 'rollback_incomplete', 'possible_inserts': len(documents)}},
                )
            except Exception as marker_error:
                current_app.logger.error('Import failure marker update failed (%s).', type(marker_error).__name__)
            return jsonify({
                'error': f'Import failed and rollback was incomplete; up to {len(documents)} records may remain. Contact support.',
                'accepted': 0,
                'rejected': 0,
                'skipped': 0,
                'errors': [],
            }), 500

        if not _release_import_batch(database, batch_id, business_id):
            return jsonify({
                'error': 'Database save failed. Records were rolled back, but retry is blocked; contact support.',
                'accepted': 0,
                'rejected': 0,
                'skipped': 0,
                'errors': [],
            }), 500
        if isinstance(error, DuplicateKeyError):
            return jsonify({
                'error': 'A record with the same business ID already exists. Review the latest data and try again.',
                'accepted': 0,
                'rejected': 0,
                'skipped': 0,
                'errors': [],
            }), 409
        return jsonify({
            'error': 'Database save failed. All records from this import were rolled back.',
            'accepted': 0,
            'rejected': 0,
            'skipped': 0,
            'errors': [],
        }), 500

    response = result.to_dict()
    response['imported'] = len(inserted_ids)
    response['message'] = f'Successfully imported {len(inserted_ids)} records.'
    return jsonify(response)


def _release_import_batch(database, batch_id, business_id):
    try:
        database.import_batches.delete_one({'_id': batch_id, 'business_id': business_id})
        return True
    except Exception as error:
        current_app.logger.error('Import batch cleanup failed (%s).', type(error).__name__)
        return False


def _get_import_references(database, business_id):
    """Load only this business's references and existing duplicate keys."""
    query = {'business_id': business_id}
    supplier_documents = list(database.suppliers.find(query))
    product_documents = list(database.products.find(query))
    supplier_ids = {
        item['supplier_id']: item['_id']
        for item in supplier_documents
    }
    product_ids = {
        item['product_id']: item['_id']
        for item in product_documents
    }
    product_prices = {
        item['product_id']: item.get('selling_price', 0)
        for item in product_documents
    }
    existing_sales_keys = set()
    for record in database.sales_records.find(query):
        logical_id = next(
            (pid for pid, object_id in product_ids.items() if object_id == record.get('product_id')),
            None,
        )
        if logical_id is not None and record.get('date'):
            record_date = record['date']
            existing_sales_keys.add((
                logical_id,
                record_date.date() if isinstance(record_date, datetime) else record_date,
            ))
    existing_order_ids = {
        order['order_id']
        for order in database.purchase_orders.find(query, {'order_id': 1})
    }
    return (
        product_documents,
        supplier_documents,
        existing_sales_keys,
        existing_order_ids,
        supplier_ids,
        product_ids,
        product_prices,
    )


@import_bp.route('/demo/load', methods=['POST'])
@login_required
def load_demo_data():
    """Persist the sample dataset in the MongoDB database."""
    if not BusinessDataService.is_demo_session():
        flash('Sample data can only be saved from the demo session.', 'error')
        return redirect(url_for('import_data.import_index'))
    if mongo.db is None:
        flash('MongoDB is not configured. Set MONGO_URI and restart the app.', 'error')
        return redirect(url_for('import_data.import_index'))

    demo_data = DemoDataService.get_all_demo_data()
    database = mongo.db
    business = database.businesses.find_one({
        'slug': DemoDataService.BUSINESS_SLUG,
    })
    if business is not None and (
        business.get('is_demo') is not True
        or business.get('owner_id') is not None
        or business.get('is_active', True) is False
    ):
        flash(
            'The reserved demo business identifier is already used by a '
            'non-demo business. No data was changed.',
            'error',
        )
        return redirect(url_for('import_data.import_index'))

    created_at = datetime.utcnow()
    if business is None:
        business_id = ObjectId()
        database.businesses.insert_one({
            '_id': business_id,
            'name': demo_data['business']['name'],
            'slug': DemoDataService.BUSINESS_SLUG,
            'owner_id': None,
            'currency': demo_data['business']['currency'],
            'locale': demo_data['business']['locale'],
            'is_active': True,
            'is_demo': True,
            'created_at': created_at,
        })
    else:
        business_id = business['_id']

    if any(
        database[collection_name].find_one({'business_id': business_id}, {'_id': 1})
        for collection_name in ('suppliers', 'products', 'sales_records', 'purchase_orders')
    ):
        flash(
            'Sample data already exists in the isolated demo business. '
            'Existing records were left unchanged.',
            'info',
        )
        return redirect(url_for('import_data.import_index'))

    supplier_ids = {supplier['supplier_id']: ObjectId() for supplier in demo_data['suppliers']}
    product_ids = {product['product_id']: ObjectId() for product in demo_data['products']}

    database.suppliers.insert_many([
        {
            **supplier,
            '_id': supplier_ids[supplier['supplier_id']],
            'business_id': business_id,
            'created_at': created_at,
        }
        for supplier in demo_data['suppliers']
    ])
    database.products.insert_many([
        {
            **product,
            '_id': product_ids[product['product_id']],
            'business_id': business_id,
            'supplier_id': supplier_ids[product['supplier_id']],
            'created_at': created_at,
        }
        for product in demo_data['products']
    ])
    database.sales_records.insert_many([
        {
            **record,
            '_id': ObjectId(),
            'business_id': business_id,
            'product_id': product_ids[record['product_id']],
            'created_at': created_at,
        }
        for record in demo_data['sales_records']
    ])
    database.purchase_orders.insert_many([
        {
            **order,
            '_id': ObjectId(),
            'business_id': business_id,
            'supplier_id': supplier_ids[order['supplier_id']],
            'created_at': created_at,
        }
        for order in demo_data['purchase_orders']
    ])

    flash(
        'Sample data added to the isolated demo business: '
        f"{len(demo_data['suppliers'])} suppliers, "
        f"{len(demo_data['products'])} products, "
        f"{len(demo_data['sales_records'])} sales records, and "
        f"{len(demo_data['purchase_orders'])} purchase orders.",
        'success',
    )
    return redirect(url_for('dashboard.index'))