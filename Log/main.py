import os
import json
import re

from neo4j import GraphDatabase
from openai import OpenAI

from json_formatter import flatten_json


# =====================================================
# CONFIGURATION
# =====================================================

class Config:

    NEO4J_URI = "bolt://localhost:7687"
    NEO4J_USER = "neo4j"
    NEO4J_PASSWORD = "neo4j"

    OPENAI_API_KEY = "YOUR_API_KEY"

    JSON_FOLDER = "./json_files"

    MODEL = "gpt-oss-120b"


driver = GraphDatabase.driver(
    Config.NEO4J_URI,
    auth=(Config.NEO4J_USER,
          Config.NEO4J_PASSWORD)
)


# =====================================================
# OPENAI
# =====================================================

def ask_llm(prompt):

    client = OpenAI(
        api_key=Config.OPENAI_API_KEY
    )

    response = client.chat.completions.create(
        model=Config.MODEL,
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ]
    )

    return response.choices[0].message.content


# =====================================================
# METADATA EXTRACTION
# =====================================================

def extract_metadata(data, filename):

    app = None
    interface = None

    app = (
        data.get("applicationName")
        or data.get("apName")
        or data.get("labels", {}).get("applicationname")
    )

    interface = (
        data.get("labels", {}).get("INTERFACE")
    )

    filename_upper = filename.upper()

    applications = [
        "MO",
        "NG",
        "AC",
        "AL",
        "CH"
    ]

    interfaces = [
        "HEL",
        "KHG",
        "CSK",
        "CGI",
        "API",
        "LOI",
        "WOR",
        "LNI",
        "NOK",
        "CKI",
        "RGD"
    ]

    if not app:

        for a in applications:

            if a in filename_upper:
                app = a
                break

    if not interface:

        for i in interfaces:

            if i in filename_upper:
                interface = i
                break

    return app, interface


# =====================================================
# STORE RECORD
# =====================================================

def store_record(tx, data, filename):

    transaction_id = data.get("objectId")

    if not transaction_id:
        return

    app, interface = extract_metadata(
        data,
        filename
    )

    direction = "OUTGOING"

    tx.run(
        """
        MERGE (t:Transaction {
            transaction_id:$transaction_id
        })

        SET t.direction=$direction

        MERGE (a:Application {
            name:$app
        })

        MERGE (i:Interface {
            name:$interface
        })

        MERGE (t)-[:BELONGS_TO]->(a)

        MERGE (t)-[:USES_INTERFACE]->(i)
        """,
        transaction_id=str(transaction_id),
        app=app,
        interface=interface,
        direction=direction
    )

    flattened = flatten_json(data)

    for path, value in flattened.items():

        key = path.split(".")[-1].lower()

        tx.run(
            """
            MATCH (t:Transaction {
                transaction_id:$transaction_id
            })

            MERGE (f:Field {
                transaction_id:$transaction_id,
                path:$path
            })

            SET f.key=$key
            SET f.value=$value

            MERGE (t)-[:HAS_FIELD]->(f)
            """,
            transaction_id=str(transaction_id),
            path=path,
            key=key,
            value=str(value)
        )


# =====================================================
# LOAD JSON FILES
# =====================================================

def load_json_files():

    with driver.session() as session:

        for file in os.listdir(
                Config.JSON_FOLDER):

            if not file.endswith(".json"):
                continue

            full_path = os.path.join(
                Config.JSON_FOLDER,
                file
            )

            try:

                with open(
                    full_path,
                    "r",
                    encoding="utf-8"
                ) as f:

                    data = json.load(f)

                session.execute_write(
                    store_record,
                    data,
                    file
                )

                print(
                    f"Loaded: {file}"
                )

            except Exception as e:

                print(
                    f"Error loading {file}"
                )
                print(e)


# =====================================================
# DYNAMIC CYPHER GENERATION
# =====================================================

def generate_cypher(field):

    return f"""
    MATCH
    (t:Transaction)-[:HAS_FIELD]->(f:Field)

    WHERE
    toLower(f.key)
    CONTAINS toLower('{field}')

    RETURN
    f.path,
    f.value
    """


# =====================================================
# QUERY DATABASE
# =====================================================

def query_database(
        transaction_id,
        application,
        interface,
        field_name):

    cypher = """
    MATCH
    (t:Transaction {
        transaction_id:$transaction_id
    })

    -[:BELONGS_TO]->
    (a:Application {
        name:$application
    })

    MATCH
    (t)-[:USES_INTERFACE]->
    (i:Interface {
        name:$interface
    })

    MATCH
    (t)-[:HAS_FIELD]->
    (f:Field)

    WHERE
    toLower(f.key)
    CONTAINS
    toLower($field_name)

    RETURN
    f.path,
    f.value
    """

    with driver.session() as session:

        result = session.run(
            cypher,
            transaction_id=transaction_id,
            application=application,
            interface=interface,
            field_name=field_name
        )

        return list(result)


# =====================================================
# LLM FIELD EXTRACTION
# =====================================================

def extract_field(question):

    prompt = f"""
    Extract only the field name.

    Examples:

    What is the IBAN?
    iban

    What is the debtor account?
    debtor account

    What is the amount?
    amount

    Question:
    {question}
    """

    return ask_llm(prompt).strip()


# =====================================================
# MAIN
# =====================================================

def main():

    print(
        "\nLoading JSON files..."
    )

    load_json_files()

    print(
        "\nPayment Graph Ready\n"
    )

    question = input(
        "Enter Query : "
    )

    transaction_id = input(
        "Transaction ID : "
    )

    application = input(
        "Application : "
    ).upper()

    interface = input(
        "Interface : "
    ).upper()

    field = extract_field(
        question
    )

    result = query_database(
        transaction_id,
        application,
        interface,
        field
    )

    if not result:

        print(
            "\nIncoming flow not found "
            "or field unavailable."
        )

        return

    print("\nAnswer\n")

    for row in result:

        print(
            f"{row['path']}"
        )

        print(
            f"Value : "
            f"{row['value']}"
        )

        print(
            "-" * 60
        )


if __name__ == "__main__":
    main()