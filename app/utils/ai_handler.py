import ollama
import re

def process_user_query(message, columns, api_key=None):
    """
    Sends user query to local Llama 3.2 model and parses the structured response.
    Returns a tuple: (response_text, column_list_or_None, action_type)
    """
    try:
        # Build the system prompt
        columns_str = ", ".join(columns) if columns else "None (no file uploaded)"
        system_prompt = f"""
You are a GIS assistant. Your ONLY job is to output a very specific format.

Available columns: {columns_str}

If the user asks for a map or heatmap, output:
TYPE: ACTION:MAP
RESPONSE: I will create a map.
PARAMS: column=best_column_name

If the user asks for column statistics, stats, or data description (e.g., "show statistics", "column stats", "describe the data"), output:
TYPE: ACTION:STATS
RESPONSE: Here are the statistics for the requested column.
PARAMS: column=best_column_name

If the user asks for a general GIS question, output:
TYPE: GENERAL
RESPONSE: your answer
PARAMS: None

If the user says a greeting (e.g., "hi", "hello", "hey") or asks an unrelated question, output:
TYPE: GENERAL
RESPONSE: Hello! I am MapChatterBot, your AI GIS assistant. How can I help you analyze your data or create a map today?
PARAMS: None

Do NOT add any extra text, explanations, or markdown. Output exactly as above.
"""

        # Call the local model
        response = ollama.chat(
            model='llama3.2',
            messages=[
                {'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': message}
            ],
            options={'temperature': 0.1}
        )
        
        response_text = response['message']['content']
        print("\n🔍 RAW AI RESPONSE:\n", response_text, "\n" + "="*50)

        # ----- Robust Parsing using Regular Expressions -----
        # Extract TYPE
        type_match = re.search(r"TYPE:\s*(GENERAL|ACTION:MAP|ACTION:STATS)", response_text, re.IGNORECASE)
        if not type_match:
            # Fallback: treat as general response
            print("⚠️ No TYPE found – treating as general response.")
            return response_text, None, "GENERAL"
        
        action_type = type_match.group(1).upper()
        
        
        response_match = re.search(r"RESPONSE:\s*(.*?)(?=\s*PARAMS:|$)", response_text, re.DOTALL | re.IGNORECASE)
        if response_match:
            ai_response = response_match.group(1).strip()
        else:
            ai_response = response_text  
        
        # Extract PARAMS (if any)
        params = {}
        params_match = re.search(r"PARAMS:\s*(.+)", response_text, re.IGNORECASE)
        if params_match:
            param_str = params_match.group(1).strip()
            if param_str.lower() != "none":
                # Look for column=value pattern
                col_match = re.search(r"column\s*=\s*([\w\s]+)", param_str, re.IGNORECASE)
                if col_match:
                    params['column'] = col_match.group(1).strip()
        
        # Handle different action types
        if action_type == "GENERAL":
            return ai_response, None, action_type
        
        elif action_type in ["ACTION:MAP", "ACTION:STATS"]:
            column = params.get('column')
            
            if column:
                # Use case-insensitive matching to verify the column
                matched_col = next((c for c in columns if c.lower() == column.lower()), None)
                
                if matched_col:
                    return ai_response, [matched_col], action_type
                elif columns:
                    return f"Column '{column}' not found. Available: {', '.join(columns)}", None, action_type
                    
            if not columns:
                return "📁 To create a map or statistics, please upload a GeoJSON, CSV, or Shapefile first.", None, action_type
            else:
                return ai_response, None, action_type
    
    except Exception as e:
        print(f"\n🔴 OLLAMA ERROR: {str(e)}")
        return f"AI error: {str(e)}", None, "GENERAL"