import os
import yaml
import logging
from typing import Any, Dict, Optional
from jinja2 import Template

class PromptManager:
    """
    A standardized prompt architecture for managing, versioning, and tracing prompts.
    Uses YAML for superior readability of multi-line prompt templates.
    """
    def __init__(self, prompts_dir: str = "prompts"):
        self.prompts_dir = prompts_dir
        self.prompts: Dict[str, Dict[str, Any]] = {}
        self.load_prompts()
        self.logger = logging.getLogger("PromptManager")

    def load_prompts(self):
        """Loads all YAML prompt definitions from the prompts directory."""
        if not os.path.exists(self.prompts_dir):
            os.makedirs(self.prompts_dir)
            return

        for filename in os.listdir(self.prompts_dir):
            if filename.endswith(".yaml") or filename.endswith(".yml"):
                prompt_name = os.path.splitext(filename)[0]
                with open(os.path.join(self.prompts_dir, filename), "r", encoding="utf-8") as f:
                    try:
                        self.prompts[prompt_name] = yaml.safe_load(f)
                    except yaml.YAMLError as e:
                        print(f"Error loading prompt {filename}: {e}")

    def get_prompt(self, name: str, version: Optional[str] = None) -> Dict[str, Any]:
        """
        Retrieves a prompt by name and optionally version.
        """
        if name not in self.prompts:
            raise ValueError(f"Prompt '{name}' not found.")
        
        return self.prompts[name]

    def render_agent(self, name: str, version: Optional[str] = None) -> Dict[str, str]:
        """
        Retrieves agent fields (role, goal, backstory) for a given prompt.
        """
        prompt_data = self.get_prompt(name, version)
        return {
            "role": prompt_data.get("role", ""),
            "goal": prompt_data.get("goal", ""),
            "backstory": prompt_data.get("backstory", "")
        }

    def render_task(self, name: str, variables: Dict[str, Any], version: Optional[str] = None) -> Dict[str, str]:
        """
        Renders task description and returns expected_output.
        """
        prompt_data = self.get_prompt(name, version)
        template_str = prompt_data.get("template", "")
        template = Template(template_str)
        rendered_description = template.render(**variables)
        
        return {
            "description": rendered_description,
            "expected_output": prompt_data.get("expected_output", "")
        }

    def get_model_settings(self, name: str) -> Dict[str, Any]:
        """Retrieves model-specific settings for a given prompt."""
        prompt_data = self.get_prompt(name)
        return prompt_data.get("model_settings", {})

# Singleton instance for easy access across the project
manager = PromptManager()
